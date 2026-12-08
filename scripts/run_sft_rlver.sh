#!/usr/bin/env bash
# SFT -> RLVR (GRPO) two-stage post-training run.
# Usage: scripts/run_sft_rlver.sh --tier configs/tier_1_single_node.yaml [--stage sft|rlvr|all]
set -euo pipefail

TIER=""
STAGE="all"
while [[ $# -gt 0 ]]; do
  case "$1" in
    --tier) TIER="$2"; shift 2 ;;
    --stage) STAGE="$2"; shift 2 ;;
    *) echo "unknown arg: $1" >&2; exit 2 ;;
  esac
done
[ -z "$TIER" ] && { echo "--tier required" >&2; exit 2; }

echo "=== Pre-scale gate: gradient parity ==="
python3 -m infra.verify_gradient_parity --config "$TIER" --ranks 8

if [ "$STAGE" = "sft" ] || [ "$STAGE" = "all" ]; then
  echo "=== Stage 1: SFT on verified chain-of-thought ==="
  # Smoke fixtures when real SFT corpora have not been fetched yet.
  if [ ! -f data/sft/openr1_math_46k_8192.jsonl ]; then
    echo "SFT sources not present — writing smoke fixtures to data/sft/"
    mkdir -p data/sft
    python3 - <<'EOF'
import json
from pathlib import Path

demo = [
    {"question": "Compute 17 * 23.",
     "answer": "17 * 23 = 17 * 20 + 17 * 3 = 340 + 51 = 391. Final answer: 391."},
    {"question": "What is the derivative of x^3?",
     "answer": "Using the power rule d/dx x^n = n x^(n-1), we get 3x^2. Final answer: 3x^2."},
    {"question": "Solve 2x + 6 = 14 for x.",
     "answer": "Subtract 6: 2x = 8. Divide by 2: x = 4. Final answer: 4."},
    {"question": "How many primes are below 20?",
     "answer": "The primes below 20 are 2, 3, 5, 7, 11, 13, 17, 19 — eight total. Final answer: 8."},
    {"question": "Evaluate sqrt(144) + sqrt(25).",
     "answer": "sqrt(144) = 12 and sqrt(25) = 5, so 12 + 5 = 17. Final answer: 17."},
    {"question": "Find the sum 1+2+...+10.",
     "answer": "Using n(n+1)/2 with n=10 gives 10*11/2 = 55. Final answer: 55."},
]
path = Path("data/sft/openr1_math_46k_8192.jsonl")
with open(path, "w") as fh:
    for i, row in enumerate(demo):
        fh.write(json.dumps({"id": f"smoke-{i}", **row}) + "\n")
print(f"wrote {path} ({len(demo)} records)")
EOF
  fi
  python3 -m post_training.sft.train_sft --tier "$TIER" --prepare-only
  # Full training (requires transformers/trl + GPU):
  #   python3 -m post_training.sft.train_sft --tier "$TIER"
  # Single-node QLoRA alternative:
  #   python3 -m infra.launchers.finetune_launcher --tier "$TIER" --backend axolotl
fi

if [ "$STAGE" = "rlvr" ] || [ "$STAGE" = "all" ]; then
  echo "=== Stage 2: RLVR with GRPO + sandboxed verifiers ==="
  FRONTIER_ALLOW_LOCAL_SANDBOX="${FRONTIER_ALLOW_LOCAL_SANDBOX:-1}" \
  python3 - <<'EOF'
import json, os, yaml, sys

tier_path = os.environ.get("TIER") or sys.argv[1] if len(sys.argv) > 1 else None
EOF
  TIER="$TIER" python3 - <<'EOF'
import json, os, yaml
from post_training.rlvr.grpo import GRPOConfig, GRPOTrainer, MockRolloutServer
from post_training.rlvr.rewards import MathVerifyReward, build_reward_suite
from post_training.rlvr.sandbox import make_sandbox, SandboxPolicy
from post_training.rlvr.reward_hacking import RewardHackDetector

tier = yaml.safe_load(open(os.environ["TIER"]))
rl = tier.get("post_training", {}).get("rlvr", {})
if not rl.get("enabled", True):
    print(json.dumps({"skipped": True, "reason": "rlvr disabled in tier"}))
    raise SystemExit(0)

policy = make_sandbox(
    runtime=rl.get("sandbox", {}).get("runtime", "gvisor"),
    policy=SandboxPolicy(
        timeout_s=float(rl.get("sandbox", {}).get("timeout_s", 30)),
        network_egress=rl.get("sandbox", {}).get("network_egress", "deny"),
    ),
)
verifiers = build_reward_suite(rl.get("reward", {}), policy)
if "math" not in verifiers:
    verifiers["math"] = MathVerifyReward()

cfg = GRPOConfig(
    rollout_n=int(rl.get("rollout_n", 8)),
    kl_coeff=float(rl.get("kl_coeff", 0.001)),
    num_iterations=int(rl.get("num_iterations", 100)),
    max_response_len=int(rl.get("max_response_len", 8192)),
    flag_rate_threshold=float(
        rl.get("reward_hacking", {}).get("flag_rate_threshold", 0.0016)
    ),
)
trainer = GRPOTrainer(
    config=cfg,
    rollout=MockRolloutServer(),   # swap with RolloutServer(base_url=...) on cluster
    verifiers=verifiers,
    detector=RewardHackDetector(flag_rate_threshold=cfg.flag_rate_threshold),
)

def task_stream():
    # Demo math tasks; production loads from post_training/envs task loaders.
    while True:
        yield [{"id": "gsm8k-demo", "prompt": "What is 2+2? End with the answer.",
                "answer": "4", "type": "math"}]

report = trainer.train(task_stream())
print(json.dumps(report, indent=2))
EOF
fi

echo "Post-training run complete."
