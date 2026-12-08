#!/usr/bin/env bash
# Build the data factory: validate blends -> run curation pipeline -> shard.
# Usage: scripts/build_data.sh [--backend local|nemo|datatrove] [--limit N]
set -euo pipefail

BACKEND="local"
LIMIT=""
FORMAT="webdataset"
BENCH_ROOT="${BENCH_ROOT:-/datasets/benchmarks}"
OUT="${FRONTIER_DATA_OUT:-./.frontier_data/shards}"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --backend) BACKEND="$2"; shift 2 ;;
    --limit)   LIMIT="$2"; shift 2 ;;
    --format)  FORMAT="$2"; shift 2 ;;
    --bench-root) BENCH_ROOT="$2"; shift 2 ;;
    --out)     OUT="$2"; shift 2 ;;
    *) echo "unknown arg: $1" >&2; exit 2 ;;
  esac
done

echo "=== [1/4] Validate blend configs ==="
python3 -m data_factory.cli validate-blend configs/data/pretraining_blend.yaml
python3 -m data_factory.cli validate-blend configs/data/annealing_cooldown.yaml

echo "=== [2/4] DCVLM mixture check ==="
python3 - <<'EOF'
from data_factory.mixtures import load_dcvlm, dcvlm_mixture
m = load_dcvlm("configs/data/dcvlm_mixture.yaml")
assert abs(sum(m.values()) - 1.0) < 1e-9
assert m["multimodal_instruction"] == 0.70
print("DCVLM mixture OK:", m)
EOF

echo "=== [3/4] Decontamination index (if benchmarks present) ==="
if [ -d "$BENCH_ROOT" ]; then
  python3 -m data_factory.cli decontam-report \
    --benchmark-root "$BENCH_ROOT" | tail -n 20
else
  echo "benchmark root $BENCH_ROOT not present — index will be empty (ok for smoke)"
fi

echo "=== [4/4] Curation pipeline -> $FORMAT shards ==="
INPUTS=()
shopt -s nullglob
for pat in data/raw/*.jsonl data/raw/*.jsonl.gz data/raw/*.tar; do
  INPUTS+=("$pat")
done
shopt -u nullglob
if [ ${#INPUTS[@]} -eq 0 ]; then
  echo "No inputs under data/raw/ — generating synthetic smoke corpus first."
  python3 - <<'EOF'
from pathlib import Path
import json
import random

random.seed(20261208)
# Sentence-structured synthetic corpus: high lexical diversity so it passes
# the quality gate (the filter correctly rejects pure gibberish).
vocab = [f"concept{i}" for i in range(400)] + [
    "gradient", "descent", "attention", "tensor", "mixture", "expert",
    "theorem", "proof", "sandbox", "verifier", "token", "context",
    "learning", "model", "system", "cluster", "parallel", "memory",
    "efficient", "structured", "deterministic", "reproducible", "stable",
]
connectors = ["therefore", "however", "consequently", "furthermore",
              "in contrast", "as a result", "specifically"]
recs = []
for i in range(500):
    words = random.sample(vocab, 60)
    sents = []
    for j in range(0, 60, 10):
        chunk = words[j : j + 10]
        conn = random.choice(connectors)
        sents.append(
            f"The {chunk[0]} of {chunk[1]} and {chunk[2]} shows that "
            f"{conn} {chunk[3]} {chunk[4]} with {chunk[5]}."
        )
    text = " ".join(sents) + f" Document {i} discusses these ideas."
    recs.append({"id": f"smoke-{i}", "text": text, "source": "smoke"})
Path("data/raw").mkdir(parents=True, exist_ok=True)
with open("data/raw/smoke.jsonl", "w") as fh:
    for r in recs:
        fh.write(json.dumps(r) + "\n")
print("wrote data/raw/smoke.jsonl")
EOF
  INPUTS=(data/raw/smoke.jsonl)
fi

LIMIT_ARGS=()
[ -n "$LIMIT" ] && LIMIT_ARGS=(--limit "$LIMIT")

python3 -m data_factory.cli run \
  --input "${INPUTS[@]}" \
  --backend "$BACKEND" \
  --format "$FORMAT" \
  --out "$OUT" \
  ${BENCH_ROOT:+--benchmark-root "$BENCH_ROOT"} \
  ${LIMIT_ARGS[@]+"${LIMIT_ARGS[@]}"}

echo "Data build complete. Shards in: $OUT"
