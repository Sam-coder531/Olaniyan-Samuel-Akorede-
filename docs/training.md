# Training Guide

> Independent initiative by Olaniyan Samuel Akorede. Commands below are the
> exact CLIs used to produce the recorded results. Nothing here claims
> frontier performance.

## 0. Environment

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"          # core + pytest + ruff
.venv/bin/pip install torch                 # training runtime
export OMP_NUM_THREADS=1                     # small-machine default
```

Recorded environment: Python 3.11, torch 2.15.0 (CPU), numpy 2.4.6.

## 1. Tiny CPU pretraining experiment (single node)

```bash
.venv/bin/python -m infra.train_single \
  --steps 200 --seq-len 64 --hidden 64 --layers 2 --heads 4 \
  --vocab 512 --warmup-steps 10 --log-every 50 \
  --data-pool data/local \
  --out .frontier_ckpt/tiny_cpu \
  --report .frontier_ckpt/tiny_cpu/report.json
```

Verified result (2026-12-08): 160,192 parameters, train loss 5.63 → 2.51,
held-out seed loss 3.40, reload parity exact, weights sha256
`85dd122de5594463…`. This is a correctness experiment (init → data → fwd →
loss → bwd → update → ckpt → reload → inference), NOT a capable model.

## 2. Distributed training (real DDP, ≥2 processes)

```bash
.venv/bin/python -m infra.train_distributed \
  --procs 2 --steps 3 --seq-len 32 --hidden 32 --layers 1 --heads 2 \
  --vocab 128 --report /tmp/ddp_report.json
```

Requires ≥2 OS processes with the gloo backend. `--procs 1` is refused
unless `--allow-single` is passed (no silent non-distributed fallback).
Exit code 7 if single-process reference and DDP disagree.

Recorded result: loss/grad/param deltas all **0.0** across 30+ tensors.

Launchers: `scripts/run_parity.sh` wraps the parity gate used in CI.

## 3. SFT (torch, masked loss, validation)

```bash
.venv/bin/python -m post_training.sft.sft_torch \
  --data data/sft/openr1_math_46k_8192.jsonl \
  --steps 100 --batch 8 --lr 3e-4 --seq-len 256 \
  --out .frontier_sft/sft_run
```

- Prompt tokens carry label `-100` and are excluded from the loss (tested).
- A tokenizer snapshot is written **inside every step directory**
  (`tokenizer.json` + `tokenizer_pre_snapshot.json`).
- Validation runs each `--val-every` steps: loss, token accuracy,
  exact-match — reported as-is (a tiny fixture gives honest low EM).

Recorded result: loss 5.94 → 3.93, 30/30 parameter tensors changed,
reload parity exact.

## 4. GRPO (torch, genuine RL)

```bash
.venv/bin/python -m post_training.rlvr.grpo_torch \
  --data data/rl/grpo_prompts_100.jsonl \
  --steps 50 --group 4 --update-epochs 3 --lr 1e-4 \
  --kl-coef 0.02 --max-new 64 \
  --out .frontier_rl/grpo_run
```

Mechanics (all tested): group sampling → graded `math_reward` →
per-token log-probs → clipped surrogate objective → KL to a **frozen**
reference copy of the initial policy. `logp_old` is snapshotted before any
update epoch. Proof of learning: reward mean moves, KL grows, and >80 % of
parameter tensors change after one step; reference tensors never move.

Recorded result: reward 0.4697 → 0.4793 over 50 steps, KL 3e-6 → 3.7e-5,
28/30 tensors/iteration. The absolute reward is low — this is a tiny
CPU policy on a toy task, not a trained assistant.

## 5. Inference

```bash
.venv/bin/python -m serving.server \
  --ckpt .frontier_ckpt/tiny_cpu --host 0.0.0.0 --port 8080
curl -s localhost:8080/health
curl -s localhost:8080/v1/model
curl -s localhost:8080/v1/generate \
  -H 'content-type: application/json' \
  -d '{"input_ids":[3,7,11],"max_tokens":16,"temperature":0.0}'
```

The checkpoint hash is verified at load. Text prompts (string) are refused
without a tokenizer — no guessed encodings.

## 6. What is deliberately NOT claimed

- No training run in this repository produces a generally capable model.
- Tier-3 (multi-node GPU) configurations are validated structurally; they
  were not executed here (no GPU) — see `docs/hardware.md`.
- Baseline open-weight models (MODE B) are never loaded implicitly.
