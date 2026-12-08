# Frontier AI Stack — Step-by-Step Runbook

Exact sequential commands to validate the environment, build the data factory,
run gradient-parity checks, execute SFT → RLVR, launch the test-time +
continual-learning inference server, and run the `inspect_ai` release gate.

All commands run from the repository root. GPU/cluster phases require the
images in `docker/`; everything below marked **(local)** runs on CPU-only
machines and is what this repository's CI executes.

---

## Phase 0 — Environment validation (local)

```bash
# 0.1 Python environment (>= 3.10)
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -e ".[dev]"            # or: numpy pyyaml pydantic requests tqdm psutil pytest
export PATH="$PWD/.venv/bin:$PATH"

# 0.2 Full validation gate: configs, data factory, parity, GRPO, PRM search,
#     Lean auditor, HippoRAG 2, Doc-to-LoRA, SEAL, OpenEvolve, ECHO,
#     reward-hacking detector, gatekeeper, blend caps
bash scripts/validate_env.sh                 # expect: ALL REQUIRED CHECKS PASSED

# 0.3 Unit + integration test suite (282 tests — every test executes real code)
FRONTIER_ALLOW_LOCAL_SANDBOX=1 OMP_NUM_THREADS=1 \
  .venv/bin/python -m pytest tests/ --tb=short   # expect: 282 passed
```

---

## Phase 1 — Build the data factory (local / CPU)

```bash
# 1.1 Validate pretraining + annealing blends (licenses, FinePDFs < 25% cap)
python3 -m data_factory.cli validate-blend configs/data/pretraining_blend.yaml
python3 -m data_factory.cli validate-blend configs/data/annealing_cooldown.yaml

# 1.2 DCVLM-Baseline 70/15/10/5 mixture check
python3 - <<'PY'
from data_factory.mixtures import load_dcvlm
m = load_dcvlm("configs/data/dcvlm_mixture.yaml")
assert abs(sum(m.values()) - 1.0) < 1e-9 and m["multimodal_instruction"] == 0.70
print("DCVLM mixture OK:", m)
PY

# 1.3 Index benchmarks for decontamination (66+ registries; set your root)
python3 -m data_factory.cli decontam-report \
  --benchmark-root /datasets/benchmarks --benchmarks gsm8k,mmlu,hle,livecodebench

# 1.4 Run the full curation pipeline:
#     ingest -> ftfy normalize -> quality -> PII -> MinHash dedup -> decontam
#     -> 500MB WebDataset shards (or --format megatron for _idx.bin)
bash scripts/build_data.sh --backend local --format webdataset
#   cluster alternative:  bash scripts/build_data.sh --backend nemo --format megatron
#   smoke-limited run:    python3 -m data_factory.cli run --input 'data/raw/*.jsonl' \
#                           --backend local --format webdataset \
#                           --benchmark-root /datasets/benchmarks --limit 1000

# 1.5 Synthetic curriculum (requires a vLLM/SGLang server; license-gated)
python3 -m data_factory.cli synthetic \
  --config configs/tier_1_single_node.yaml \
  --topics data/synthetic_topics.txt --out data/synthetic/textbooks.jsonl
```

---

## Phase 2 — Mandatory pre-scale gradient-parity gate (local)

```bash
# 2.1 Standalone parity run (token-level loss aggregation, gradient norms,
#     per-parameter deltas, seq-mean negative control, ZeRO-2 CPU-offload Adam)
bash scripts/run_parity.sh --tier configs/tier_2_mid_cluster.yaml --ranks 4
#   or directly:
python3 -m infra.verify_gradient_parity --config configs/tier_2_mid_cluster.yaml --ranks 4
#   expect: "All parity checks passed. Cluster launch authorized." (exit 0)

# 2.2 Capacity probe + launch plan inspection (dry-run, no cluster needed)
python3 - <<'PY'
import yaml
from infra.cluster import plan_capacity
print(plan_capacity(yaml.safe_load(open("configs/tier_2_mid_cluster.yaml"))))
PY
```

> The launchers in `infra/launchers/` invoke this gate automatically and
> **refuse to start the cluster** if it fails (skip only for debugging with
> `--skip-parity`).

---

## Phase 3 — SFT → RLVR (GRPO) post-training

```bash
# 3.1 Stage 1: SFT on verified chain-of-thought
#     (smoke fixtures are written automatically when real corpora are absent)
TIER=configs/tier_1_single_node.yaml bash scripts/run_sft_rlver.sh \
  --tier configs/tier_1_single_node.yaml --stage sft

#     Full training on a GPU node (TRL path):
python3 -m post_training.sft.train_sft --tier configs/tier_1_single_node.yaml
#     Single-node QLoRA via Axolotl:
python3 -m infra.launchers.finetune_launcher --tier configs/tier_1_single_node.yaml --backend axolotl

# 3.2 Stage 2: critic-free GRPO with deterministic verifiers inside
#     hardware-isolated sandboxes (gVisor default; egress denied;
#     reward-hacking detector armed at the 0.16% baseline)
FRONTIER_ALLOW_LOCAL_SANDBOX=1 bash scripts/run_sft_rlver.sh \
  --tier configs/tier_1_single_node.yaml --stage rlvr
#   cluster: FRONTIER_SANDBOX=gvisor (default) — no local-sandbox override needed
#   outputs: GRPO report JSON with gate PASS/FAIL + detector flag_rate

# 3.3 Agentic environment suites (Prime Verifiers V1, SWE-smith, APIGen-MT,
#     ToolACE, OS-Atlas/AgentNet/FigmaTrace/UI-TARS — OSWorld-Verified excluded)
python3 - <<'PY'
from post_training.envs.task_loaders import suite_catalog, load_suite
print(suite_catalog())
print("swe_smith tasks loaded:", len(load_suite("swe_smith")))
PY
```

---

## Phase 4 — Test-time + continual-learning inference server

```bash
# 4.1 Launch the real server (SGLang shown; vLLM via inference.engine: vllm)
python3 scripts/run_serving.sh --tier configs/tier_1_single_node.yaml
#   or directly:
python3 -m serving.engine   # prints the exact server argv for your tier
#   FP8/MXFP8 + SpecScale speculative decoding come from the tier's
#   inference.quantization / inference.speculative blocks.

# 4.2 Test-time compute scaling (best-of-N | beam | MCTS | budget-forcing
#     with PRM step verification and early branch pruning)
python3 -m serving.tts.controller \
  --config configs/tier_1_single_node.yaml \
  --prompt "Prove that the sum of the first n odd numbers is n^2."
#   offline wiring check (mock engine):
python3 -m serving.tts.controller --config configs/tier_1_single_node.yaml \
  --prompt "demo" --mock --strategy mcts

# 4.3 Continual learning + memory on the serving path (local smoke)
bash scripts/run_serving.sh --tier configs/tier_1_single_node.yaml --mock
#   exercises: test-time search, HippoRAG 2 recall, SEAL self-edit loop
#   (Doc-to-LoRA / Titans are imported by beyond_frontier.continual and
#    attach to the same server process in the GPU image)

# 4.4 Formal verification + evolution jobs (run alongside the server)
python3 -m beyond_frontier.formal.lean_auditor   # audits bundled examples
python3 beyond_frontier/evolution/openevolve.py  # OpenEvolve demo evolution
```

---

## Phase 5 — Evaluation + FAIL-CLOSED release gate

```bash
# 5.1 Run the configured benchmark suites with a track:
#     HLE, ARC-AGI-3, LiveCodeBench, AgentSafe, Golden Regression, ...
python3 -m evals.harness --config configs/tier_1_single_node.yaml \
  --suites hle,livecodebench,agentsafe --track dev --limit 5 \
  --json-out .frontier_evals/eval_report.json
#   The report ALWAYS carries evaluation_track + a data-side
#   contamination probe (train_eval_ngram_overlap) — a missing probe is
#   rejected by the gate.

#     DEMO wiring validation only (expects BLOCK — demo evidence is
#     rejected by design; never used for promotion):
bash scripts/run_gate.sh --tier configs/tier_1_single_node.yaml --demo
#   expect: decision BLOCK, failed gates include demo_evidence,
#           exit 0 with "OK: demo/oracle evidence correctly REJECTED"

# 5.2 Lean statement-faithfulness audit (bundled example pairs)
#     — run_gate.sh does this automatically; UNVERIFIED (no Lean binary)
#     is NOT a pass and blocks promotion.

# 5.3 Full release gate: mandatory evidence + suite floors + contamination
#     probe + reward-hacking + Lean + safety + golden + checkpoint hash
#     + evaluation track -> PROMOTE (HMAC-signed) / BLOCK
bash scripts/run_gate.sh --tier configs/tier_1_single_node.yaml
#   explicit inputs (what run_gate.sh wires together):
python3 -m evals.gatekeeper \
  --report .frontier_evals/eval_report.json \
  --tier configs/tier_1_single_node.yaml \
  --lean-audit .frontier_evals/lean_audit.json \
  --detector .frontier_evals/detector_report.json \
  --baseline baselines/golden_v1.json \
  --manifest .frontier_ckpt/tiny_cpu/step_00000199/MANIFEST.json \
  --checkpoint 85dd122de5594463... \
  --decision-out .frontier_evals/decision.json
#   PROMOTE requires EVERY mandatory gate + FRONTIER_GATE_HMAC_KEY;
#   exit 0 => PROMOTE (signed), exit 1 => BLOCK (do not ship)
```

---

## Cluster launchers (Phase 2 gate runs first, always)

```bash
# Tier 3 frontier MoE on NVL72 (Megatron-Core: TP+PP+EP+CP, 1M ctx)
python3 -m infra.launchers.megatron_launcher --tier configs/tier_3_frontier_nvl72.yaml \
  --nodes node001 node002 ... --nproc-per-node 8

# Tier 2 mid cluster (TorchTitan: FSDP2 + MXFP8 + FlashAttention + Liger)
python3 -m infra.launchers.torchtitan_launcher --tier configs/tier_2_mid_cluster.yaml

# TPU v7 Ironwood (MaxText)
python3 -m infra.launchers.maxtext_launcher --tier configs/tier_3_frontier_nvl72.yaml

# Decentralized / over-internet (Prime Intellect: DiLoCo + TOPLOC + SHARDCAST)
python3 -m infra.launchers.prime_launcher --tier configs/tier_2_mid_cluster.yaml \
  --sites sites.json --dry-run
python3 -m infra.launchers.prime_launcher --tier configs/tier_2_mid_cluster.yaml --simulate
```

---

## Docker

```bash
docker compose -f docker/docker-compose.yaml build data-factory     # CPU curation
docker compose -f docker/docker-compose.yaml run data-factory validate-blend configs/data/pretraining_blend.yaml
docker build -f docker/Dockerfile.train  -t frontier-train  .      # GPU training (Megatron+gVisor)
docker build -f docker/Dockerfile.serve  -t frontier-serve  .      # SGLang/vLLM + TTS + memory
docker build -f docker/Dockerfile.eval   -t frontier-eval   .      # inspect_ai + gatekeeper
docker build -f docker/Dockerfile.dev    -t frontier-dev    .      # CI image (runs validate_env.sh)
```

---

## Phase 6 — Real distributed verification (local, ≥2 CPU processes)

```bash
# 6.1 True DDP: 2 OS processes, gloo backend, single-process reference
#     parity gate (loss/grad/param deltas must be exactly 0.0)
.venv/bin/python -m infra.train_distributed --procs 2 --steps 3 \
  --seq-len 32 --hidden 32 --layers 1 --heads 2 --vocab 128 \
  --report /tmp/ddp_report.json
#   expect: exit 0, "ok": true, all deltas 0.0 (exit 7 on mismatch)
#   --procs 1 is REFUSED without --allow-single (no silent fallback)

# 6.2 Full lifecycle on one node: init → data → fwd → loss → bwd → update
#     → ckpt → reload → inference (held-out seeds)
.venv/bin/python -m infra.train_single --steps 200 --seq-len 64 \
  --hidden 64 --layers 2 --heads 4 --vocab 512 --data-pool data/local \
  --out .frontier_ckpt/tiny_cpu --report .frontier_ckpt/tiny_cpu/report.json
```

---

## Phase 7 — Supply chain (secrets, SBOM, vulnerabilities, non-root images)

```bash
# 7.1 Secret scan + SBOM + pip-audit (fail-closed; explicit opt-out only)
bash scripts/supply_chain.sh
#   offline: FRONTIER_SKIP_VULN_AUDIT=1 bash scripts/supply_chain.sh
#   expect: secret-scan PASS, sbom PASS, vuln-audit PASS|SKIPPED(explicit)

# 7.2 SBOM alone (CycloneDX JSON, self-contained)
.venv/bin/python scripts/gen_sbom.py --out sbom.cdx.json

# 7.3 Docker images are non-root (`USER frontier` in all 5 files);
#     CI asserts `docker run --rm --entrypoint id frontier-dev:ci -u` != 0
```

---

## Phase 8 — Fail-closed gate tests (every rejection path)

```bash
# 8.1 Rejection battery: demo/oracle/gold markers, each missing-evidence
#     kind, UNVERIFIED Lean, hash mismatch, tampered signature, unsigned
#     PROMOTE, track mismatch, floor failures
.venv/bin/python -m pytest tests/test_gate_failclosed.py tests/test_evals.py \
  --tb=short
#   expect: all passed

# 8.2 Demo gate end-to-end (must BLOCK, script exits 0)
bash scripts/run_gate.sh --tier configs/tier_1_single_node.yaml --demo
```

---

## Phase 9 — Versioning & rollback (evolution + continual weights)

```bash
# 9.1 Evolution: per-generation immutable snapshots, RNG-state restore,
#     rollback — and NEVER auto-deploys (report field "auto_deploy": false)
.venv/bin/python -m pytest tests/test_versioning.py --tb=short

# 9.2 Continual weights: eval gate BEFORE apply, provenance chain,
#     exact rollback (WeightVersionStore)
.venv/bin/python -m pytest tests/test_versioning.py -k WeightVersion \
  --tb=short
```

---

## Phase 10 — Docs + final verification

```bash
# 10.1 Documentation set (honest scope, no trained-model claims)
#      docs/{architecture,training,data-licensing,hardware,security,
#      evaluation,model-card,reproducibility}.md + this runbook

# 10.2 Final full-suite run before any release decision
FRONTIER_ALLOW_LOCAL_SANDBOX=1 OMP_NUM_THREADS=1 \
  .venv/bin/python -m pytest tests/ --tb=short   # expect: 282 passed

# 10.3 Release decision (signed only when everything above is green)
bash scripts/run_gate.sh --tier configs/tier_1_single_node.yaml
```

---

## Success criteria (all must hold before a checkpoint ships)

| # | Gate | Command | Pass condition |
|---|------|---------|----------------|
| 1 | Environment | `scripts/validate_env.sh` | `ALL REQUIRED CHECKS PASSED` |
| 2 | Tests | `FRONTIER_ALLOW_LOCAL_SANDBOX=1 .venv/bin/python -m pytest tests/` | `282 passed` |
| 3 | Blend audit | `frontier-data validate-blend` | `ok: true`, FinePDFs < 25%, no blocked licenses |
| 4 | DDP parity | `python -m infra.train_distributed --procs 2 ...` | exit 0, all deltas 0.0 |
| 5 | GRPO RLVR | `scripts/run_sft_rlver.sh --stage rlvr` | `gate: PASS`, flag_rate < 0.16% |
| 6 | Serving | `scripts/run_serving.sh --mock` + `/v1/generate` | hash-verified load, streaming works |
| 7 | Supply chain | `scripts/supply_chain.sh` | RESULT: PASS |
| 8 | Demo gate | `scripts/run_gate.sh --demo` | decision **BLOCK** (demo evidence rejected) |
| 9 | Release gate | `scripts/run_gate.sh` | `decision: PROMOTE` **with signature** + `verify_decision` true; exit 0 |
