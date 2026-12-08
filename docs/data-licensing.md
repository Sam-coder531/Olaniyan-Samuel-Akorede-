# Data Licensing & Provenance

> Fail-closed policy: a mixture only trains if every source license is on
> the commercial-safe allowlist and every cap holds. Unknown ≠ allowed.

## Policy layers

1. **Per-document provenance** (`data_factory/provenance.py::
   DocumentProvenance`) — required fields: `source_name`, `source_url`,
   `license`, `attribution`, `collection_date`, `retrieved_by`, `modality`,
   `document_id`, `content_sha256`. Unknown license strings raise
   `ProvenanceError`. `commercial_safe` requires both an allowlisted
   license AND `license_verified=True`.
2. **Mixture audit** (`data_factory/mixtures.py::audit_blend`) — strict by
   default:
   - `LICENSE_BLOCKLIST_PREFIX`: `research-only`, `non-commercial`, `nc-`,
     `ai2 impact`, `olmo 2.1` → violation;
   - anything not on `LICENSE_ALLOWLIST` → violation;
   - `license: unknown` → violation;
   - per-source `max_fraction` caps enforced after normalization
     (water-filling).
3. **Manifest validation** (`MixtureManifest.validate`) — weights must sum
   to 1.0, FinePDFs share **strictly < 25 %**, commercial mode drops
   unverified components (recorded in `blocked_sources`), DCVLM split must
   equal 70/15/10/5 exactly when declared.
4. **Gatekeeper** — a contaminated or license-blocked mixture never
   reaches a PROMOTE decision (evidence is mandatory).

## The pretraining blend (`configs/data/pretraining_blend.yaml`)

| source | license | role |
|---|---|---|
| dclm_baseline | Apache-2.0 | general web |
| fineweb_edu / fineweb_2 / finemath | ODC-BY | filtered web / math |
| local test set | CC0-1.0 | fixtures, `data/local/` |
| finepdfs | ODC-BY | PDFs, **hard cap 25 %** (configured 0.25 share ceiling; actual weight is 0.01) |
| ~~dolma_3~~ | ~~OLMo 2.1 / AI2 ImpACT~~ | **REMOVED** — non-commercial terms, blocked by policy |

The removed dolma mass was redistributed to Apache-2.0 / ODC-BY sources.
`commercial_safe_sources()` returns the allowed/blocked split explicitly.

## DCVLM mixture (`configs/data/dcvlm_mixture.yaml`)

Four-way split: `multimodal_instruction 0.70`, `text_only 0.15`,
`image_caption_pairs 0.10`, `interleaved_documents 0.05` — the builders
(`dcvlm_mixture()`, `load_dcvlm()`) and the provenance constant
(`DCVLM_REQUIRED_SPLIT`: train/val/test/unlabeled 70/15/10/5) are asserted
equal in tests. A mismatched declared split raises `LicenseError`.

## Decontamination

- `Decontaminator` (n-gram index, default n=13) marks contaminated docs
  with source attribution; `is_contaminated(text) -> (hit, source)`.
- The eval harness attaches a **data-side probe** to every report:
  `train_eval_ngram_overlap` with `overlap_rate`/`score_delta` vs the
  training corpus. Zero overlap expected for disjoint suites; the gate
  rejects anything above `contamination_max_score_delta` (0.02) and rejects
  a MISSING probe outright.

## Prohibition list (never in training data)

- OSWorld-Verified GUI traces (excluded by policy from GUI training data).
- Any corpus whose license is not registered and verified.
- Auto-download of terabyte-scale corpora — downloads are explicit,
  operator-driven steps only.
