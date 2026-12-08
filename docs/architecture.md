# Architecture — Frontier AI Stack (independent foundation-model platform)

> Independent initiative by **Olaniyan Samuel Akorede**. This is a research
> platform. The model is NOT trained to frontier capability and no benchmark
> score in this repository is claimed as a trained result.

## Design principle: MODE A first

| Mode | Meaning | Where enforced |
|---|---|---|
| **MODE A** (default) | Independent foundation model: random init, custom BPE tokenizer, own weights, own pretrain → SFT → RL → inference pipeline | `models/registry.py` — `build_independent_model()` refuses pretrained checkpoint ids (`IndependentModeError`), config keys `pretrained`/`checkpoint` with HF-style ids |
| **MODE B** (opt-in) | Research baselines on open-weight models | explicit `mode="baseline"` + `checkpoint=<id>` only; never the default of any builder, script, Docker image, or compose service |

There is **no silent fallback** between the modes. Selecting a pretrained
checkpoint under MODE A raises; serving/evaluating a baseline requires the
caller to say so.

## Layer map

```
configs/          3 hardware tiers + data mixtures (license-audited)
data_factory/     ingest → provenance → license audit → dedup → decontam
                  → shard → manifests (fail-closed audits)
models/           config, tokenizer (BPE + modality tokens), layers
                  (dense/MoE/Mamba-2/MLA/hybrid), modalities (vision,
                  audio, video, spatial, action), initialization,
                  checkpoint (sha256 fail-closed), registry, pretraining
infra/            optimizers, LR schedules, checkpoint controller,
                  train_single (tiny CPU experiment), train_distributed
                  (real torch DDP, ≥2 processes, parity gate)
post_training/    sft/ (masked-loss SFT + tokenizer snapshot), rlvr/
                  (GRPO in torch: policy+reference, clipped objective,
                  KL; sandbox with audit + argv exec; rewards)
serving/          HTTP API: health/model/generate/stream/metrics,
                  KV-cache accounting, continuous batching, speculative
                  interface (honestly reported when unavailable),
                  PRM scorer (heuristic labelled, never as learned RM)
evals/            suites, harness (track separation, data-side
                  contamination probe), gatekeeper (FAIL-CLOSED release
                  gate, HMAC-signed decisions)
beyond_frontier/  formal (Lean 4 auditor, UNVERIFIED≠PASS), continual
                  (Doc-to-LoRA, Titans, SEAL, HippoRAG2, weight
                  versioning with eval-gated rollback), evolution
                  (versioned history + rollback, never auto-deploys),
                  world_model, sandbox backends
scripts/          validate_env, build_data, run_sft_rlver, run_serving,
                  run_parity, run_gate (fail-closed), supply_chain
docker/           5 images, all non-root (`USER frontier`)
.github/workflows ai-platform.yml: lint → tests → supply chain →
                  docker non-root verification
tests/            282 tests across 17 files — every test executes real
                  code (training, HTTP, subprocess DDP, tamper detection)
```

## Data flow (one training run)

1. `configs/data/pretraining_blend.yaml` → `audit_blend()` — commercial-safe
   license allowlist, FinePDFs < 25 % cap, decontamination flags.
2. `data_factory` builds provenance records (source, license, attribution,
   dates, filter history, dedup, decontamination) per document.
3. `infra.train_single` (or `train_distributed` with real DDP) initializes a
   random model (`models.initialization`), trains, checkpoints with sha256
   manifests, and verifies reload parity.
4. `post_training.sft` → masked-loss SFT with validation; tokenizer
   snapshot embedded in every step directory.
5. `post_training.rlvr.grpo_torch` → GRPO with frozen reference model and
   KL penalty; sandboxed reward execution.
6. `evals.harness` → suites + contamination probe + `evaluation_track`.
7. `evals/gatekeeper` → mandatory-evidence fail-closed gate; PROMOTE only
   with full evidence + HMAC signature. Demo/oracle evidence always BLOCKs.

## Integrity contracts (do not weaken)

- Checkpoints: sha256 manifest, `strict_verify=True` rejects tampering.
- Tokenizer: format version + corpus fingerprint; round-trip tested.
- Lean: `passed ⇔ status == PASS`; UNVERIFIED never passes.
- Gate: missing evidence ⇒ BLOCK; unsigned PROMOTE impossible.
- DDP: single vs distributed parity must be exact (delta 0.0) or exit 7.
- Sandbox: argv-only execution, audit JSONL per call, local runtime
  `production_ready=False`.
