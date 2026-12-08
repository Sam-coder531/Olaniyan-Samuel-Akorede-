#!/usr/bin/env bash
# Supply-chain gate: secret scan + SBOM + vulnerability audit.
#
# Exit contract (fail-closed, no `|| true` anywhere):
#   0  — every enabled stage passed
#   1  — a stage FAILED (secret found, audit found vulns, SBOM empty, ...)
#   2  — a required stage could not run and no explicit opt-out was set
#
# Explicit opt-outs (never silent):
#   FRONTIER_SKIP_VULN_AUDIT=1   — offline environment; audit stage reported
#                                  as SKIPPED in the summary (exit still 0
#                                  only when every other stage passes).
set -euo pipefail
cd "$(dirname "$0")/.."

PY="${FRONTIER_PYTHON:-python3}"
if [ -x .venv/bin/python ]; then PY=.venv/bin/python; fi
FAIL=0
SUMMARY=()

echo "== [1/3] secret scan =="
# Patterns that must never appear in tracked source (files, not history:
# git-history scanning is CI's job via the gitleaks action).
HITS_FILE="$(mktemp)"
set +e
grep -rInE \
  -e 'AKIA[0-9A-Z]{16}' \
  -e 'ghp_[A-Za-z0-9]{36}' \
  -e 'github_pat_[A-Za-z0-9_]{22,}' \
  -e 'sk-[A-Za-z0-9]{20,}' \
  -e '-----BEGIN (RSA|EC|OPENSSH|PGP) PRIVATE KEY-----' \
  -e 'xox[baprs]-[A-Za-z0-9-]{10,}' \
  --exclude-dir=.git --exclude-dir=.venv --exclude-dir=node_modules \
  --exclude-dir=.frontier_ckpt --exclude-dir=.frontier_sft \
  --exclude-dir=.frontier_rl --exclude-dir=.frontier_serve \
  --exclude-dir=.frontier_evals \
  --exclude='*.lock' --exclude='*.min.js' \
  . > "$HITS_FILE" 2>/dev/null
GREP_STATUS=$?
set -e
# grep: 0 = matches found, 1 = no matches (OK), >=2 = scan error (FAIL)
if [ "$GREP_STATUS" -ge 2 ]; then
  echo "FAIL: secret scan could not run (grep status $GREP_STATUS)"
  rm -f "$HITS_FILE"
  FAIL=1
  SUMMARY+=("secret-scan: FAIL (scan error)")
elif [ "$GREP_STATUS" -eq 0 ]; then
  echo "FAIL: possible secrets found:"
  cat "$HITS_FILE"
  rm -f "$HITS_FILE"
  FAIL=1
  SUMMARY+=("secret-scan: FAIL")
else
  rm -f "$HITS_FILE"
  echo "OK: no secret patterns in tracked source"
  SUMMARY+=("secret-scan: PASS")
fi

echo "== [2/3] SBOM =="
$PY scripts/gen_sbom.py --out sbom.cdx.json
N_COMP=$($PY -c "import json;print(len(json.load(open('sbom.cdx.json'))['components']))")
if [ "$N_COMP" -lt 5 ]; then
  echo "FAIL: SBOM has only $N_COMP components"
  FAIL=1
  SUMMARY+=("sbom: FAIL")
else
  echo "OK: $N_COMP components"
  SUMMARY+=("sbom: PASS ($N_COMP components)")
fi

echo "== [3/3] vulnerability audit =="
if [ "${FRONTIER_SKIP_VULN_AUDIT:-0}" = "1" ]; then
  echo "SKIPPED: FRONTIER_SKIP_VULN_AUDIT=1 (explicit opt-out)"
  SUMMARY+=("vuln-audit: SKIPPED (explicit opt-out)")
elif command -v pip-audit >/dev/null 2>&1; then
  if pip-audit -r requirements.lock; then
    echo "OK: no known vulnerabilities in locked deps"
    SUMMARY+=("vuln-audit: PASS")
  else
    echo "FAIL: pip-audit reported vulnerabilities"
    FAIL=1
    SUMMARY+=("vuln-audit: FAIL")
  fi
else
  echo "pip-audit not installed — run: pip install pip-audit"
  echo "or set FRONTIER_SKIP_VULN_AUDIT=1 for offline environments"
  FAIL=1
  SUMMARY+=("vuln-audit: FAIL (pip-audit missing, no opt-out)")
fi

echo
echo "== supply-chain summary =="
for line in "${SUMMARY[@]}"; do echo "  $line"; done
if [ "$FAIL" -ne 0 ]; then
  echo "RESULT: FAIL"
  exit 1
fi
echo "RESULT: PASS"
