# TRACE

> **Understand what you're seeing. Follow the evidence.**

TRACE is a digital evidence and context workspace for examining claims, organising traceable source references, documenting uncertainty, and publishing cited reports by choice. It is designed to assist investigation—not to issue automated truth verdicts.

**Founder and Creator:** Olaniyan Samuel Akorede. Code may be AI-assisted; no claim is made that the founder personally wrote every line of code.

## Delivery status

TRACE is a development build in this repository. **There is no verified public TRACE deployment URL.** The existing connected databases and deployment are associated with other product work and have not been repurposed. The TRACE database migration has not been applied to a Supabase project, and no external service has been configured or tested end to end. CI exercises the migration in an isolated in-memory PGlite fixture with a minimal `auth` shim; that is not a live Supabase integration test.

| Area | Current behavior | Status |
| --- | --- | --- |
| Investigation workspace | Local draft workflow; sentence-boundary claim suggestions; manual edits; claim-level source references; supporting, contradicting and contextual relationships; uncertainty and limitations | Implemented locally; tested at the utility level |
| URL handling | Accepts secure public HTTPS references; TRACE does not fetch user-submitted URLs or follow redirects | Local validation implemented; no URL retrieval integration |
| Uploads | JPEG, PNG, WebP and PDF up to 10 MB; browser-side signature check and SHA-256 digest | Local-only; file bytes are not uploaded, retained, scanned, OCR'd or provenance-checked |
| Optional AI | Server-configurable OpenAI-compatible claim-splitting suggestions with explicit consent | Not configured by default; no truth assessment or hidden reasoning returned |
| Published fact-check search | Optional Google Fact Check Tools API references with explicit consent | Not configured by default; returned reviews remain unverified citations |
| Report | Cited JSON snapshot and print/PDF view; source URL omitted unless explicitly included | Local report workflow implemented |
| Accounts and cloud workspace | Supabase auth, owner-scoped workspace queries, report versions, private/unlisted/public visibility, saved reports and account deletion | Requires a separate TRACE Supabase project and reviewed migration; selected SQL flows run in PGlite, but real Supabase auth/RLS is not end-to-end tested |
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

- `NEXT_PUBLIC_TRACE_SUPABASE_URL` and `NEXT_PUBLIC_TRACE_SUPABASE_PUBLISHABLE_KEY`: values for a **dedicated TRACE Supabase project only**.
- `NEXT_PUBLIC_SITE_URL`: canonical HTTPS site URL after a domain is chosen and checked.
- `TRACE_AI_BASE_URL`, `TRACE_AI_API_KEY`, `TRACE_AI_MODEL`: optional server-only AI configuration. Configure only a trusted HTTPS provider endpoint and disclose its actual processing terms before enabling it.
- `FACT_CHECK_API_KEY`: optional server-only Google Fact Check Tools API key.

Presence in the environment is not an end-to-end health check. `/api/health` reports configuration presence and explicitly distinguishes it from verified service behavior.

## Supabase setup — not yet performed

`supabase/migrations/202611300001_trace_core.sql` is a draft, additive schema for a **new, dedicated TRACE project**. It has not been applied to any Supabase project or validated against a live database. The test suite executes it twice in an isolated in-memory PGlite/PostgreSQL-compatible fixture with a minimal `auth` shim and exercises selected RPC, correction-history, sample RLS, sharing and moderation paths. This does not emulate every Supabase behavior or replace review and live integration tests. Do not run it against an existing shared project or production database without a separate review, backup and explicit authorization.

Before enabling cloud features:

1. Create or designate a dedicated TRACE Supabase project, review its region, billing, auth settings and retention terms, and do not reuse an unrelated product database.
2. Review the migration and test it against a disposable, empty project first. Verify every table, RPC, trigger, grant and RLS policy, including cross-account access tests, before using any real data.
3. Configure Supabase Auth redirect URLs and email delivery for the exact chosen HTTPS deployment. Configure suitable CAPTCHA and provider-level rate limits.
4. Assign staff roles only after independently verifying the account UUID. The migration intentionally exposes no browser role-assignment function.
5. Run account, private/unlisted/public visibility, link revocation, correction-history, moderation, and account-deletion tests before accepting real submissions.

The migration explicitly comments that it is intended for a dedicated TRACE project. Its contents are not proof that the policies are effective; they need live integration tests and security review.

## Deployment

This is a server-rendered Next.js application, not a static GitHub Pages export. A standard Next.js host (for example, a separately reviewed Vercel project or a Node.js server) is required for API routes and shared reports. The repository workflow at `.github/workflows/trace-checks.yml` runs install, typecheck, tests and a production build; it does **not** deploy the app.

For a production deployment:

1. Review the destination project and build settings before connecting this repository. Do not silently overwrite an unrelated EQUINOX deployment.
2. Run `npm ci`, `npm run typecheck`, `npm test` and `npm run build` in CI.
3. Configure only the required environment variables in the host's secret manager. Leave optional integrations unset until their terms, consent text, limits and failure states are reviewed.
4. Deploy to a staging URL first; verify security headers, auth redirects, email recovery, RLS, report visibility, report revocation, moderation, error handling and the mobile/accessibility experience.
5. Select a canonical URL only after domain and trademark checks. TRACE remains a provisional name; no trademark clearance or domain availability is claimed.
6. Publish the final jurisdiction-specific privacy notice, terms, contact and retention settings before accepting public submissions.

No deployment, database migration or external integration has been performed by this repository change. See [deployment checklist](docs/deployment.md) and [security notes](docs/security.md).

## Tests

The current test command runs TRACE claim-extraction, validation, local-storage, report-snapshot and isolated PGlite migration/RPC tests alongside the repository's existing EQUINOX mathematical and cryptographic tests. The SQL fixture covers selected behavior with stubbed Supabase auth; it does **not** verify every Supabase policy, real auth integration, external APIs, browser flows, production rate limiting or deployment.
