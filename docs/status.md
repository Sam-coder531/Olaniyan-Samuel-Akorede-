# TRACE implementation status

**State:** development build; external setup pending. **Verified public TRACE URL:** none.

## Verified in this repository

- Next.js app router pages for investigation, methodology, privacy, terms, FAQ, about/founder, help/contact, auth, workspace, explore and shared reports.
- Browser-local claim extraction, HTTPS validation, upload signature checking, local SHA-256, report snapshot generation and JSON/print output.
- Consent-gated optional API route code for configured AI claim-splitting and published fact-check references; neither is configured by default.
- Draft Supabase migration, owner-scoped RLS policies, report/version RPCs, moderation/admin RPCs and role checks are present. CI applies the migration twice in an isolated in-memory PGlite/PostgreSQL-compatible fixture with a minimal Supabase `auth` shim, then exercises selected URL, save/version, sample owner-isolation, public-report and moderation flows. It remains **unapplied to Supabase** and is not fully integration-tested against Supabase.
- Local verification passes: `npm run typecheck`, `npm test` (30 tests), and `npm run build`. CI is configured to run the same checks. PGlite covers selected migration/RPC paths; this does not cover live Supabase, browser end-to-end behavior or deployment.

## Not done / not verified

- No dedicated TRACE Supabase project, live schema migration, test users or Supabase RLS integration tests.
- No cloud authentication/report persistence, public/unlisted sharing, correction/moderation workflow or account deletion tested end to end.
- No AI or Google API keys configured; no provider request verified.
- No file upload, OCR, cloud storage, malware scan, provenance/C2PA verification or arbitrary URL fetching.
- No distributed rate limit, audit/monitoring service, independent security audit or legal review.
- No production domain selection, trademark check, public deployment or deployment URL.

## Existing products and external resources

The existing EQUINOX application code is still present in the repository. Connected shared Supabase projects and the existing Vercel project were inspected read-only earlier in the session; none was modified or selected for TRACE. The old GitHub Pages publishing workflow was replaced by validation-only CI because the TRACE app requires a Next.js server runtime.
