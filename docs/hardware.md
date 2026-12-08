# Hardware Tiers

Three tier configs live in `configs/`. Each declares its hardware
honestly; **a tier configuration is never claimed to run on smaller
hardware than it requires.**

| Tier | Config | Accelerators | Memory | Purpose |
|---|---|---|---|---|
| 1 | `configs/tier_1_single_node.yaml` | 0–1 GPU (CPU works) | ~4 GB | development, tiny CPU experiments, gate demos |
| 2 | `configs/tier_2_mid_cluster.yaml` | 8 GPUs | ~64 GB/GPU | DDP/FSDP2 research runs, mid-size SFT/RL |
| 3 | `configs/tier_3_large.yaml` | 64+ GPUs, multi-node | ~80 GB/GPU | full pretraining (planned; NOT executed here) |

## What was actually executed in this environment (2026-12-08)

- Host: Linux, CPU-only (torch reports `cuda: False`), ~3.7 GB RAM
  available, Python 3.11, torch 2.15.0.
- `infra.train_single` 200-step tiny run — **executed, green**.
- `infra.train_distributed --procs 2` (gloo CPU DDP) — **executed, green**,
  parity deltas 0.0.
- Torch SFT + GRPO tiny runs — **executed, green**.
- Serving E2E (HTTP, streaming, batching) — **executed, green**.
- Docker image *builds* are configured but were not built in this session
  (no Docker daemon); CI verifies them (`.github/workflows/ai-platform.yml`).

## What was NOT executed (recorded honestly)

- **No GPU runs.** Tier-2/Tier-3 training commands are provided in the
  runbook but have not been run here; no GPU metrics are claimed.
- **No multi-node runs.** FSDP2/NCCL paths are structured but unverified
  beyond the gloo 2-process test.
- **gVisor (`runsc`) / Firecracker** are not installed here; the sandbox
  code detects their absence, reports `production_ready=False` for the
  local runtime, and refuses to pretend otherwise.
- Large-corpus ingestion (FinePDFs, DCLM, …) — no downloads were
  performed; only local fixtures (`data/local/`, 40 CC0 documents) and
  small JSONL fixtures were used.

## Rule

Never publish results from a run whose tier differs from the config that
declared it. The gatekeeper's `evaluation_track` (dev/research/prod) plus
the tier's `promotion.required_track` enforce separation at release time.
