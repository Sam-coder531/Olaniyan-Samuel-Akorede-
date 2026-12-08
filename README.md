# Olaniyan-Samuel-Akorede-

## Frontier Multimodal & Beyond-Frontier AI Stack

This repository also hosts a complete, production-ready **7-layer training,
post-training, agentic execution, continual-learning, and evaluation stack**
for a frontier multimodal system:

| Layer | Package | Contents |
| --- | --- | --- |
| 1. Foundation & hybrid backbone | `models/` | Path A permissive open-weight adapters (DeepSeek-V4 / Qwen-3.6 / Gemma-4 / OLMo-3 …), Path B LatentMoE + MLA + 7:1 hybrid Mamba-2/Gated-MLA + MTP + tri-mode diffusion + Chameleon-style early fusion, Chinchilla & serving-optimal calculators |
| 2. Data factory | `data_factory/` | NeMo Curator / DataTrove ingestion, ftfy + classifier quality + PII, CUDA MinHash dedup, 66+ benchmark decontamination, pretrain/anneal/DCVLM 70-15-10-5 mixtures, Distilabel-style synthetic curriculum, WebDataset + Megatron `_idx.bin` shards |
| 3. Distributed training | `infra/` | Megatron-Core / TorchTitan / Axolotl-TRL / MaxText-TPU v7 / Prime Intellect DiLoCo+TOPLOC+SHARDCAST launchers and the **mandatory `verify_gradient_parity.py` gate** |
| 4. Post-training | `post_training/` | SFT loaders for Nemotron-Cascade-2 / OpenR1 / MathX / AgentTrove, critic-free **GRPO**, Math-Verify + sandboxed unit-test + environment verifiers, gVisor/microVM sandboxes with egress lockdown, reward-hacking detectors (0.16% baseline), agentic env registry (OSWorld-Verified excluded) |
| 5. Serving & test-time compute | `serving/` | SGLang/vLLM FP8/MXFP8 + SpecScale speculative decoding, best-of-N / beam / **MCTS** / **budget-forcing** controllers with PRM (Qwen2.5-Math-PRM, OmegaPRM, GenPRM) step verification |
| 6. Beyond-frontier | `beyond_frontier/` | **SEAL**, **Doc-to-LoRA**, Titans/δ-mem fast weights, **HippoRAG 2** (PPR memory), **Lean 4 statement-faithfulness auditor** (blocks `sorry`/unapproved axioms), DeepSeek-Prover-V2-style proving, **OpenEvolve**, **ECHO** world-model objective |
| 7. Evaluation & release gate | `evals/` | `inspect_ai` harness over HLE / ARC-AGI-3 / OSWorld 2.0 / LiveCodeBench / AgentSafe / private golden suite; gatekeeper blocks promotion on contamination, reward-hacking, faithfulness, or safety-floor failures |

**Start here → [RUNBOOK.md](RUNBOOK.md)** for the exact sequential CLI
commands (validate → data → parity → SFT → RLVR → serving → release gate).

Quick start:

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
export PATH="$PWD/.venv/bin:$PATH"
make validate   # full environment + component gate
make test       # 135-test verification suite
make data       # build curation pipeline -> shards
make parity     # mandatory pre-scale gradient-parity gate
make posttrain  # SFT -> GRPO RLVR (local sandbox)
make serve      # test-time search + continual memory smoke
make gate       # inspect_ai eval + release decision (demo mode)
```

Hardware-tier configs: `configs/tier_1_single_node.yaml`,
`configs/tier_2_mid_cluster.yaml`, `configs/tier_3_frontier_nvl72.yaml`.
Container images: `docker/`.

---

# TRACE

> **Understand what you're seeing. Follow the evidence.**

TRACE is a digital evidence and context workspace for examining claims, organising traceable source references, documenting uncertainty, and publishing cited reports by choice. It is designed to assist investigation—not to issue automated truth verdicts.

**Founder and Creator:** Olaniyan Samuel Akorede.

## Delivery status

TRACE is a full server-rendered Next.js application. Its production build is deployed on Vercel at [trace-evidence-platform.vercel.app](https://trace-evidence-platform.vercel.app/) (deployment `dpl_7xsum5vy3fLUgGoDXqtquJEZXPMo`, source commit `41c6f94516f0ac3cb111604972c69d0863534340`). Vercel reports the production build READY with the alias assigned; its build includes dynamic API routes and `/r/[token]`. However, the project has Deployment Protection set to `all_except_custom_domains` and the deployment is marked `public: false`, so unauthenticated public access is not verified and may require Vercel login. GitHub Pages also serves a **static-only edition** at [sam-coder531.github.io/Olaniyan-Samuel-Akorede-](https://sam-coder531.github.io/Olaniyan-Samuel-Akorede-/); it cannot run API routes or dynamic shared reports. The owner explicitly authorized applying TRACE to the existing shared `appmint` Supabase project, which serves other products and shares Auth users; it is not dedicated or independently production-reviewed.

| Area | Current behavior | Status |
| --- | --- | --- |
| Investigation workspace | Local draft workflow; sentence-boundary claim suggestions; manual edits; claim-level source references; supporting, contradicting and contextual relationships; uncertainty and limitations | Implemented locally; tested at the utility level |
| URL handling | Accepts secure public HTTPS references; TRACE does not fetch user-submitted URLs or follow redirects | Local validation implemented; no URL retrieval integration |
| Uploads | JPEG, PNG, WebP and PDF up to 10 MB; browser-side signature check and SHA-256 digest | Local-only; file bytes are not uploaded, retained, scanned, OCR'd or provenance-checked |
| Optional AI | Server-configurable OpenAI-compatible claim-splitting suggestions with explicit consent | Not configured by default; no truth assessment or hidden reasoning returned |
| Published fact-check search | Optional Google Fact Check Tools API references with explicit consent | Not configured by default; returned reviews remain unverified citations |
| Report | Cited JSON snapshot and print/PDF view; source URL omitted unless explicitly included | Local report workflow implemented |
| Accounts and cloud workspace | Supabase auth, owner-scoped workspace queries, report versions, private/unlisted/public visibility and saved reports | Schema is on the owner-selected shared `appmint` project; Auth is shared across its apps, and real Supabase auth/RLS is not end-to-end tested. Self-service deletion is removed from the TRACE source and the database RPC fails closed; a TRACE-only deletion process is not implemented |
| Sharing, corrections and moderation | Public/unlisted report route, report feedback forms, correction history, role-gated admin/moderation panels | UI and SQL are present; selected RPC/queue paths run in PGlite, but live database workflows remain unverified |
| Operations | Health/configuration endpoint and in-process throttling | No distributed rate limiting, upload scanning, durable monitoring or production security audit |

The fictional examples on the homepage are labelled as fictional. Public report listings are empty unless real authors publish reports to a configured TRACE database.

## Local development

Requirements: Node.js 22 or later and npm.

```bash
npm ci
npm run dev        # http://localhost:3000
npm run typecheck
npm test
npm run build
npm start          # serves the production build on port 3000
```

The app can run without external credentials. In that state, drafts are stored only in the current browser; account, cloud-sharing, AI and published fact-check search functions report that they are not configured. No cloud share link is fabricated.

## Environment configuration

Copy `.env.example` to `.env.local` for local work. `.env*` files are ignored by Git. Never put provider secrets in `NEXT_PUBLIC_*` variables.

- `NEXT_PUBLIC_TRACE_SUPABASE_URL` and `NEXT_PUBLIC_TRACE_SUPABASE_PUBLISHABLE_KEY`: TRACE's public Supabase endpoint and publishable key. This deployment currently uses the explicitly owner-approved shared `appmint` project; it is not a dedicated TRACE backend.
- `NEXT_PUBLIC_SITE_URL`: canonical HTTPS site URL after the full Vercel production deployment and alias are verified.
- `TRACE_AI_BASE_URL`, `TRACE_AI_API_KEY`, `TRACE_AI_MODEL`: optional server-only AI configuration. Configure only a trusted HTTPS provider endpoint and disclose its actual processing terms before enabling it.
- `FACT_CHECK_API_KEY`: optional server-only Google Fact Check Tools API key.

Presence in the environment is not an end-to-end health check. `/api/health` reports configuration presence and explicitly distinguishes it from verified service behavior.

## Supabase setup and safety notes

Migrations `202611300001_trace_core`, `trace_url_validator_fix` and `trace_function_acl_hardening` were applied to the owner-selected shared `appmint` project after explicit approval. Live checks confirmed the expected TRACE tables, enabled RLS, private save/moderation RPC ACLs, shared-report reads and public HTTPS URL validation. The old Auth signup trigger was confirmed before migration 004 and has now been removed; see the live migration note below.

A read-only audit found that the prior live `delete_my_account()` RPC deleted the caller's shared `auth.users` identity, which is referenced by other products. Migration `20261201044221_trace_shared_auth_safety.sql` was applied to `appmint-556860` as `trace_shared_auth_safety` (version `20261201044221`): the Auth-wide TRACE signup trigger was removed, on-demand profile initialization was added, and the account-deletion RPC now fails closed with browser/service-role execution revoked. Catalog checks verified the trigger is absent and the function ACLs match the intended state. The migration changed function/trigger definitions and grants only; no rows were intentionally modified. The TRACE source removes its self-service deletion control; any older deployment may still display the control, but the live RPC fails closed. A TRACE-only data-deletion workflow remains unimplemented.

This project contains other products, shares `auth.users`, and is not a dedicated TRACE backend. Supabase Auth's global `site_url` was last observed at `https://trace-evidence-platform.vercel.app/`, with that redirect in the allowlist; because Auth is shared, changing its default site URL may affect other apps. No backup, independent security audit, live cross-account RLS exercise, or end-to-end account/report workflow test was performed. CI runs selected behavior in an isolated PGlite fixture; it does not emulate every Supabase behavior or prove production isolation. Do not apply these migrations to another shared or production project without a separate review, backup and explicit authorization.

Before enabling public cloud workflows:

1. Reconfirm the Vercel production alias and Supabase Auth `site_url`/redirect allowlist before changing them; the last read-only check observed `https://trace-evidence-platform.vercel.app/`. These Auth settings are global to the shared project.
2. Configure suitable CAPTCHA and provider-level abuse controls, then test signup, login, password recovery, cross-account RLS, private/unlisted/public visibility, token revocation, correction history and moderation. Keep account deletion disabled until a reviewed TRACE-only deletion workflow is implemented; never delete a shared `auth.users` identity as TRACE account deletion.
3. Assign staff roles only after independently verifying the account UUID. The migration intentionally exposes no browser role-assignment function.
4. Keep AI/fact-check APIs and cloud file storage disabled until their secrets, policies, consent, retention, scanning and failure behavior are reviewed.

The migrations were designed for an isolated TRACE project; applying them to shared `appmint` was an owner-directed exception. The Auth trigger has been removed, but the shared Auth configuration and cross-product environment still need dedicated live integration and security review.

## Deployment

The full server-rendered Next.js build is deployed on Vercel at [trace-evidence-platform.vercel.app](https://trace-evidence-platform.vercel.app/), with dynamic API routes and `/r/[token]` included in the successful build. Vercel reports the production deployment READY and its alias assigned. The project currently enables Deployment Protection for non-custom domains (`ssoProtection: all_except_custom_domains`; deployment `public: false`), so anonymous public access still needs confirmation or a protection/domain change. GitHub Pages hosts a separate static-only edition; it cannot run API routes or dynamic shared reports. The GitHub Pages workflow deploys that export, while `.github/workflows/trace-checks.yml` checks the full Next.js app.

For a production deployment:

1. Review the destination project and build settings before connecting this repository. Do not silently overwrite an unrelated EQUINOX deployment.
2. Run `npm ci`, `npm run typecheck`, `npm test` and `npm run build` in CI.
3. Configure only the required environment variables in the host's secret manager. Leave optional integrations unset until their terms, consent text, limits and failure states are reviewed.
4. Deploy to a staging URL first; verify security headers, auth redirects, email recovery, RLS, report visibility, report revocation, moderation, error handling and the mobile/accessibility experience.
5. Select a canonical URL only after domain and trademark checks. TRACE remains a provisional name; no trademark clearance or domain availability is claimed.
6. Publish the final jurisdiction-specific privacy notice, terms, contact and retention settings before accepting public submissions.

The full Vercel build is deployed, but anonymous access to its protected alias and end-to-end Supabase workflows have not been verified. GitHub Pages remains static-only. See [deployment checklist](docs/deployment.md) and [security notes](docs/security.md).

## Tests

The current test command runs TRACE claim-extraction, validation, local-storage, report-snapshot and isolated PGlite migration/RPC tests alongside the repository's existing EQUINOX mathematical and cryptographic tests. The SQL fixture covers selected behavior with stubbed Supabase auth; it does **not** verify every Supabase policy, real auth integration, external APIs, browser flows, production rate limiting or deployment.
