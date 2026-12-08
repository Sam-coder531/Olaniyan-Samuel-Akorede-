# Security Model

> Honest scope: this is a **research platform**. Controls below are real
> and tested, but nothing here is claimed as a production-grade boundary
> unless explicitly marked.

## 1. RL/agent sandbox (`post_training/rlvr/sandbox.py`)

| Runtime | Isolation | Status |
|---|---|---|
| `SubprocessSandbox` | POSIX rlimits + argv-only exec | **NON-PRODUCTION** — no kernel syscall filtering; opt-in via `FRONTIER_ALLOW_LOCAL_SANDBOX=1`; `production_ready=False` |
| `GVisorSandbox` | gVisor `runsc` runtime | `production_ready=True` **only if** the gVisor binary/runtime is actually detected at execution time; otherwise refuses |
| `MicroVMSandbox` | Firecracker microVM | same detection-gated contract |

Tested properties (see `tests/test_sandbox_security.py`):

- **No shell**: commands are argv lists; payloads like `$(id)` / backticks
  reach the program literally (proved with `echo`).
- **Untrusted completions travel via stdin only** — the container reward
  verifier runs `["timeout","60","python","/verifier/verify.py", ...]` with
  `stdin=completion`; an injection payload arrives byte-exact and is never
  interpolated into a command line.
- **Audit log**: every execution appends JSONL (runtime, argv hash,
  exit code, timing, egress policy, `production_ready`).
- **Proxy env vars are a TRIPWIRE, not a boundary** — `http_proxy` is set
  to a black-hole address to catch accidental egress; documented as
  `NOT a security boundary` in the code.
- Env is rebuilt from a whitelist (secrets in the parent env are not
  inherited); per-task temp workdirs are created and cleaned.
- Wall-clock and CPU rlimits kill runaway processes (tested).

## 2. Network / secrets / supply chain

- `scripts/supply_chain.sh`: pattern-based secret scan (fails on hit),
  CycloneDX SBOM generation (`scripts/gen_sbom.py`, self-contained),
  `pip-audit` vulnerability audit (explicit `FRONTIER_SKIP_VULN_AUDIT=1`
  opt-out for offline runs — never silent).
- `requirements.lock`: exact pins of the verified environment.
- CI (`.github/workflows/ai-platform.yml`): ruff → full test suite →
  supply-chain gate + gitleaks history scan → Docker build with a
  **non-root assertion** (`id -u` must not be 0).
- All five Docker images run as `USER frontier` (non-root).

## 3. Checkpoint & artifact integrity

- Every checkpoint has a `MANIFEST.json` with `weights_sha256`;
  loading with `strict_verify=True` recomputes and raises on mismatch
  (tamper test flips a byte → rejected).
- Serving refuses to load a checkpoint whose hash does not match the
  manifest (`LoadedModel` verification).
- Release decisions are HMAC-SHA256 signed; `verify_decision()` recomputes
  the payload. Unsigned PROMOTE is impossible (`unsigned_decision` gate).
  Key: `FRONTIER_GATE_HMAC_KEY` or `.frontier_evals/gate_key` (0600).

## 4. Evaluation integrity (anti-fake)

The gatekeeper **fails closed** on: demo/oracle/gold-as-prediction
evidence, missing suites/contamination/detector/Lean/safety/golden/
manifest evidence, UNVERIFIED Lean status, checkpoint hash mismatch,
wrong `evaluation_track`, failed floors, missing HMAC key. Every rejection
path has a dedicated test in `tests/test_gate_failclosed.py`.

## 5. Known limitations (explicit)

- No seccomp/AppArmor profiles ship with the local sandbox.
- The HMAC key is symmetric; key rotation is manual.
- Secret scanning is pattern-based; CI adds gitleaks for history.
- No external penetration test has been performed.
