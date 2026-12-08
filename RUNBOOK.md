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

# 0.3 Unit + integration test suite (135 tests)
python3 -m pytest tests/ -q                  # expect: all passed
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

## Phase 5 — `inspect_ai` evaluation + release gate

```bash
# 5.1 Run the configured benchmark suites:
#     HLE, ARC-AGI-3, OSWorld 2.0, LiveCodeBench, AgentSafe, Golden Regression
python3 -m evals.harness --config configs/tier_1_single_node.yaml \
  --model Qwen/Qwen3.6-27B --json-out .frontier_evals/eval_report.json

#     (local, no model — DEMO wiring validation only; never for promotion)
bash scripts/run_gate.sh --tier configs/tier_1_single_node.yaml --demo

# 5.2 Lean statement-faithfulness audit (bundled example pairs)
#     — run_gate.sh does this automatically as step [2/3]

# 5.3 Full release gate: suite floors + contamination probe + reward-hacking
#     rate + faithfulness + safety floor + golden regression -> PROMOTE/BLOCK
bash scripts/run_gate.sh --tier configs/tier_1_single_node.yaml \
  --model Qwen/Qwen3.6-27B
#   explicit inputs:
python3 -m evals.gatekeeper \
  --report .frontier_evals/eval_report.json \
  --tier configs/tier_1_single_node.yaml \
  --lean-audit .frontier_evals/lean_audit.json \
  --detector .frontier_evals/detector_report.json \
  --baseline baselines/golden_v1.json \
  --checkpoint checkpoints/step-20000 \
  --decision-out .frontier_evals/promotion_decision.json
#   exit 0 => PROMOTE (checkpoint may ship); exit 1 => BLOCK (do not ship)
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

## Success criteria (all must hold before a checkpoint ships)

| # | Gate | Command | Pass condition |
|---|------|---------|----------------|
| 1 | Environment | `scripts/validate_env.sh` | `ALL REQUIRED CHECKS PASSED` |
| 2 | Tests | `python3 -m pytest tests/ -q` | exit 0 |
| 3 | Blend audit | `frontier-data validate-blend` | `ok: true`, FinePDFs ≤ 25% |
| 4 | Gradient parity | `scripts/run_parity.sh` | exit 0 (blocks all launchers) |
| 5 | GRPO RLVR | `scripts/run_sft_rlver.sh --stage rlvr` | `gate: PASS`, flag_rate < 0.16% |
| 6 | Serving TTS | `scripts/run_serving.sh --mock` | best-of-N/MCTS returns scored candidate |
| 7 | Release gate | `scripts/run_gate.sh` | `decision: PROMOTE`, exit 0 |
