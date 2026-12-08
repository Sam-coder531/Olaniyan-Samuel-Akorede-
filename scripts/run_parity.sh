#!/usr/bin/env bash
# Mandatory pre-scale gradient-parity gate (standalone).
# Usage: scripts/run_parity.sh [--tier configs/tier_2_mid_cluster.yaml] [--ranks N]
set -euo pipefail
TIER="configs/tier_2_mid_cluster.yaml"
RANKS=4
while [[ $# -gt 0 ]]; do
  case "$1" in
    --tier) TIER="$2"; shift 2 ;;
    --ranks) RANKS="$2"; shift 2 ;;
    *) echo "unknown arg: $1" >&2; exit 2 ;;
  esac
done
exec python3 -m infra.verify_gradient_parity --config "$TIER" --ranks "$RANKS"
