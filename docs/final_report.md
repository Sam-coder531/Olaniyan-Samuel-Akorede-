# Final Report — Independent AI Research/Training Platform (A–P)

**Repo:** `Olaniyan-Samuel-Akorede-` · **Branch:** `arena/a2a49183-olaniyan-samuel-akorede`
**Commits:** `996ab8a` (7-layer stack) → `b9997b9` (fail-closed gate + verification suite)
**PR:** #30 (open; **no merge to main without explicit approval**)
**Owner:** Olaniyan Samuel Akorede — independent initiative. The model is
**not** trained to frontier capability; no benchmark score below is claimed
as a trained result.

---

## A. Repaired files (defects fixed, with evidence)

| file | defect | fix |
|---|---|---|
| `models/config.py` (R1) | heads pop-once crash | idempotent head resolution |
| `models/layers/mamba2.py` (R2) | A_dt 4-D broadcast crash | broadcast fix; probe green |
| `models/layers/hybrid.py` (R3) | FFN type dispatch | type-dispatch |
| `models/layers/mla.py` (R4) | `arange` shape bug | `arange(total_len)`; DENSE/MOE/Mamba2/MLA fwd+bwd green |
| `models/layers/latent_moe.py` | 814M-param latent clamp bug (OOM/SIGKILL) | `latent_dim=min(cfg, hidden)`; MoE tiny run 28.7M→small |
| `models/registry.py` | F821 `load_checkpoint` undefined | lazy import from `models.adapters` |
| `beyond_frontier/formal/lean_auditor.py` | no honest status contract | `AuditReport.status`/`passed`/`source_sha256`; UNVERIFIED≠PASS |
| `beyond_frontier/formal/prover.py` | 3-tuple unpack of `run_lean` (crash) | 4-tuple unpack (5 sites) |
| `data_factory/mixtures.py` | license audit fail-open | `audit_blend` fail-closed + blocklist `ai2 impact`/`olmo 2.1` |
| `data_factory/provenance.py` | ODC-BY missing from commercial-safe set | registered (attribution license, commercial-OK) |
| `configs/data/pretraining_blend.yaml` | dolma_3 non-commercial license in blend | **removed**, mass redistributed to Apache-2.0/ODC-BY |
| `post_training/rlvr/rewards.py` (R5) | `bash -c <<<` shell injection | argv-only `timeout python verify.py` + stdin passthrough |
| `post_training/rlvr/sandbox.py` | no audit trail | `_audit` wired into gVisor/microVM exec; audit JSONL |
| `serving/server.py` | loaded lexicographically-oldest step | `sorted(...)[-1]` → latest sha |
| `serving/prm/scorer.py` | heuristic could read as learned RM | `is_learned`/`backend_label` exposed |
| `evals/gatekeeper.py` | **fail-open gate** (missing evidence could PROMOTE) | full fail-closed rewrite (see K) |
| `evals/harness.py` | no track, no contamination probe | `--track` + data-side probe on every report |
| `scripts/validate_env.sh` | expected old fail-open gate + Lean PASS | new contract checks; Lean UNVERIFIED handled honestly |
| `scripts/run_gate.sh` | demo expected PROMOTE | rewritten: demo must BLOCK |
| `docker/*` (5 files) | ran as root; `|| pip install` fallbacks; serve defaulted to Qwen | `USER frontier`; fail-closed installs; MODE A default CMD |
| `tests/test_beyond_frontier.py`, `tests/test_evals.py` | asserted old fail-open contract | inverted to fail-closed contract (never weakened) |

## B. New files (main)

`models/{initialization,checkpoint,registry,model,pretraining}.py`,
`models/tokenizer/bpe.py`, `models/modalities/` (vision/audio/video/
spatial/fusion/synthetic), `infra/{optimizers,schedulers,checkpoint_manager,
train_single,train_distributed}.py`, `data_factory/{provenance,
local_datasets}.py`, `post_training/sft/sft_torch.py`,
`post_training/rlvr/grpo_torch.py`, `serving/server.py`,
`evals/gatekeeper.py` (rewrite), `beyond_frontier/continual/
weight_versioning.py`, `beyond_frontier/evolution/versioning.py`,
`scripts/{supply_chain.sh,gen_sbom.py,run_gate.sh rewrite}`,
`.github/workflows/ai-platform.yml`, `requirements.lock`, `sbom.cdx.json`
(generated, ignored), `tests/` +10 files (see D), `docs/` 8 documents,
`RUNBOOK.md` phases 6–10.

## C. Removed / excluded

- **dolma_3** from the pretraining blend (non-commercial AI2 ImpACT license).
- OSWorld-Verified traces — excluded from GUI training data (policy).
- Shell-interpreter reward execution (R5) — replaced by argv+stdin.
- Docker default `Qwen/Qwen3.6-27B` serve command — replaced by MODE A
  checkpoint; MODE B is an explicit override only.
- `|| pip install` fallbacks in Dockerfiles.
- No TRACE/portfolio code was deleted or overwritten.

## D. Test commands + results

```bash
FRONTIER_ALLOW_LOCAL_SANDBOX=1 OMP_NUM_THREADS=1 \
  .venv/bin/python -m pytest tests/ --tb=short
#  → 282 passed in ~31s   (baseline was 135; +147 new tests)

.venv/bin/ruff check models infra data_factory post_training serving \
  evals beyond_frontier tests scripts
#  → All checks passed!

bash scripts/validate_env.sh
#  → ALL REQUIRED CHECKS PASSED ✔

FRONTIER_SKIP_VULN_AUDIT=1 bash scripts/supply_chain.sh
#  → secret-scan PASS, sbom PASS (48 components), RESULT: PASS
```

New test areas (all execute real code — training steps, subprocess DDP,
HTTP servers, tamper detection, injection attempts):
`test_foundation_model` (MODE A/B, random init, weight updates, MoE clamp),
`test_tokenizer`, `test_checkpoint_training` (tamper/verify + **2-process
DDP parity**), `test_grpo_sft_torch`, `test_serving_api` (live HTTP E2E),
`sandbox_security`, `provenance_licenses`, `versioning`,
`gate_failclosed` (30+ rejection paths), plus updated evals/beyond_frontier.

## E. GPU results

**None — no GPU in this environment** (torch 2.15.0, `cuda: False`).
Tier-2/Tier-3 configs exist and are structurally validated; no GPU metric
is claimed. See `docs/hardware.md`.

## F. Docker results

Images not built locally (no Docker daemon). Configured: 5 non-root
images (`USER frontier`), compose MODE A default, CI job builds
`Dockerfile.dev` and **asserts container uid ≠ 0**.

## G. Training results (recorded, reproducible)

| run | result |
|---|---|
| `train_single --steps 200` | 160,192 params; loss 5.63→2.51; held-out (unseen seeds) 3.40; reload parity exact; EXIT 0 |
| `train_distributed --procs 2 --steps 3` | gloo DDP; loss/grad/param deltas **all 0.0** (30+ tensors); EXIT 0 |
| torch SFT (100 steps) | loss 5.94→3.93; 30/30 tensors changed; parity exact; tokenizer embedded per step |
| torch GRPO (50 steps) | reward 0.4697→0.4793; KL 3e-6→3.7e-5; 28/30 tensors/iter; reference frozen |
| serving E2E | hash-verified load; generate/stream/metrics OK; 4-concurrent → 3 batches; spec decoding reported `available: false` honestly |

## H. Parameter count

Tiny reference checkpoint: **160,192** parameters (2-layer MLA+Mamba2+MoE
hybrid, vocab 512). Larger probe configs measured earlier: 28,742,144
(MoE variant) and 28.7M (clamped latent-MoE). All MODE A random-init.

## I. Checkpoint hash

`weights_sha256 = 85dd122de5594463…` (full digest in
`.frontier_ckpt/tiny_cpu/step_00000199/MANIFEST.json`); SFT variant
`c570589960bf2d28…`. Verified on load; byte-flip tamper → rejected
(tested).

## J. Security audit

- Sandbox: argv-only exec (injection payload byte-exact via stdin), audit
  JSONL per call, proxy tripwire labelled NON-PRODUCTION, local runtime
  `production_ready=False`, gVisor/microVM detection-gated, rlimit kill
  tested, env whitelist.
- Supply chain: secret scan (fails on hit), CycloneDX SBOM, pip-audit in
  CI, `requirements.lock`, gitleaks history scan in CI, non-root images.
- Artifacts: sha256 manifests; HMAC-signed gate decisions with
  `verify_decision()`; tamper tests.
- Known limits recorded in `docs/security.md` (no seccomp profiles, no
  external pentest, symmetric HMAC key).

## K. Gate verification (fail-closed)

`evals/gatekeeper.py` rejects, each with a dedicated test:
missing evidence (7 kinds: suites, contamination, detector, Lean, safety,
golden, manifest) · demo/oracle/gold-as-prediction markers · UNVERIFIED or
FAIL Lean · checkpoint hash mismatch/absent manifest · wrong/missing
`evaluation_track` vs tier · failed suite/safety/golden floors · high
flag-rate · **unsigned PROMOTE** (no key) · tampered signature.

Verified live:
```
bash scripts/run_gate.sh --tier configs/tier_1_single_node.yaml --demo
→ decision BLOCK; failed: demo_evidence,missing:detector_report,
  reward_hacking,statement_faithfulness; exit 0
  "OK: demo/oracle evidence correctly REJECTED"
```
Real promotion requires full evidence + `FRONTIER_GATE_HMAC_KEY` and
produces a signature that `verify_decision()` checks.

## L. Incomplete / not executed (honest)

- GPU/multi-node training (no hardware) — Tier2/3 commands provided, unrun.
- Docker image builds (no daemon) — CI-verified instead.
- gVisor/Firecracker runtimes not installed here — detection-gated refusal.
- Large-corpus ingestion (no downloads; local fixtures only).
- `pip-audit` not run locally (no network to vuln DB) — explicit
  `FRONTIER_SKIP_VULN_AUDIT=1` used; CI runs it.
- `inspect_ai` path requires optional dependency (guarded, returns None).
- Lean binary absent → audits report UNVERIFIED (never PASS) by design.

## M. Exact commands

```bash
# pretrain
.venv/bin/python -m infra.train_single --steps 200 --seq-len 64 \
  --hidden 64 --layers 2 --heads 4 --vocab 512 --warmup-steps 10 \
  --data-pool data/local --out .frontier_ckpt/tiny_cpu \
  --report .frontier_ckpt/tiny_cpu/report.json

# distributed parity
.venv/bin/python -m infra.train_distributed --procs 2 --steps 3 \
  --seq-len 32 --hidden 32 --layers 1 --heads 2 --vocab 128 \
  --report /tmp/ddp_report.json

# SFT
.venv/bin/python -m post_training.sft.sft_torch \
  --data data/sft/openr1_math_46k_8192.jsonl --steps 100 \
  --batch 8 --lr 3e-4 --seq-len 256 --out .frontier_sft/sft_run

# GRPO
.venv/bin/python -m post_training.rlvr.grpo_torch \
  --data data/rl/grpo_prompts_100.jsonl --steps 50 --group 4 \
  --update-epochs 3 --lr 1e-4 --kl-coef 0.02 --out .frontier_rl/grpo_run

# inference
.venv/bin/python -m serving.server --ckpt .frontier_ckpt/tiny_cpu \
  --host 0.0.0.0 --port 8080
curl -s localhost:8080/v1/generate -H 'content-type: application/json' \
  -d '{"input_ids":[3,7,11],"max_tokens":16,"temperature":0.0}'

# evaluation + gate
.venv/bin/python -m evals.harness --config configs/tier_1_single_node.yaml \
  --suites hle,livecodebench --track dev --limit 5 \
  --json-out .frontier_evals/eval_report.json
bash scripts/run_gate.sh --tier configs/tier_1_single_node.yaml --demo  # BLOCK
bash scripts/run_gate.sh --tier configs/tier_1_single_node.yaml        # real
```

## N. Updated architecture

See `docs/architecture.md` — MODE A/B enforcement table, layer map,
data flow, integrity contracts. Stack: `configs → data_factory → models →
infra → post_training → serving → evals → beyond_frontier`, with
`scripts/` + `docker/` + CI wrapping verification.

## O. 28-area coverage

The directive's 28 test areas map onto the 16 test files / 282 tests:
config+mixtures, data factory, provenance+licenses, tokenizer, foundation
model (init/arch/MoE/modalities), checkpoint integrity, training loops,
distributed parity, SFT, GRPO, sandbox security, rewards/detector, serving
API+engine+PRM+TTS, formal/Lean, continual+evolution versioning, evals
suites/harness/gatekeeper (unit + fail-closed battery), gate scripts,
supply chain. No file-exists-only or import-only tests; no weakened
assertions — old fail-open tests were **inverted to the strict contract**.

## P. Status & next steps

- Branch pushed: `b9997b9`; **PR #30 open — awaiting explicit approval to
  merge to main.**
- Green: pytest 282 · ruff clean · validate_env PASSED · demo gate BLOCK
  (correct) · supply chain PASS.
- Next (hardware-gated): Tier-2/3 runs, gVisor/Firecracker validation,
  Docker builds in CI, real benchmark evaluation with a trained model —
  none claimed until executed.
