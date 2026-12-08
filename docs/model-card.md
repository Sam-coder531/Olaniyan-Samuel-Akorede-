# Model Card — `tiny_cpu` reference checkpoint

**Owner:** Olaniyan Samuel Akorede (independent research initiative)
**Status:** engineering-correctness artifact. **Not a capable language
model. Not frontier. Not trained for deployment.**

## Model description

| field | value |
|---|---|
| name | `tiny_cpu` (experiment checkpoint) |
| architecture | hybrid transformer: MLA attention + Mamba-2 SSM blocks + shared-expert MoE MLP |
| parameters | **160,192** |
| tokenizer | custom byte-level BPE, vocab 512 (learned on synthetic pool + local fixtures) |
| context | 64–128 tokens (config-dependent) |
| initialization | **random (MODE A)** — never loaded from a pretrained checkpoint |
| weights sha256 | `85dd122de5594463…` (full digest in `.frontier_ckpt/tiny_cpu/step_*/MANIFEST.json`) |
| config hash | recorded in manifest, verified at load |

## Training data (what actually ran)

- Synthetic patterned token streams (`models/pretraining.py`) with held-out
  seeds for evaluation.
- `data/local/` — 40 hand-authored CC0-1.0 documents for provenance/decontam
  testing.
- No external web-scale corpus was downloaded or trained on in this
  environment.

## Training procedure (recorded run)

- `infra.train_single`, 200 steps, AdamW lr 1e-3, warmup 10, batch 4×64.
- Train loss 5.63 → 2.51; held-out-seed loss 3.40 (unseen seeds).
- Checkpoint → reload parity exact (bit-for-bit loss equality).
- SFT variant (`c570589960bf2d28…`): masked loss 5.94 → 3.93 on the local
  math fixture (1 pair validation — EM reported honestly as ~0).

## Intended use

- Regression testing of the training/serving/gate pipeline.
- Demo of fail-closed evaluation gates.
- Base object for DDP parity and GRPO-update tests.

## Out-of-scope uses (do not)

- Any user-facing assistant, benchmark comparison, or product.
- Claiming training results on HLE/GPQA/etc. — fixture scores measure the
  pipeline, not intelligence.

## Limitations

- Tiny capacity: cannot learn general language.
- CPU-only provenance: no GPU throughput or scaling claims.
- BPE trained on synthetic/local text only → poor coverage of natural text.

## MODE B note

Open-weight baselines (e.g. Qwen/Llama ids) can be evaluated only via the
explicit baseline path (`mode="baseline"` + checkpoint id). They are never
loaded by default anywhere in this repository.
