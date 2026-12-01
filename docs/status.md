# TRACE implementation status

**State:** shared Supabase backend is configured and the full Vercel production build is READY with an assigned alias. **Verified unauthenticated public TRACE URL:** none (Vercel protection remains enabled).

## Verified in this repository

- Next.js app router pages for investigation, methodology, privacy, terms, FAQ, about/founder, help/contact, auth, workspace, explore and shared reports.
- Browser-local claim extraction, HTTPS validation, upload signature checking, local SHA-256, report snapshot generation and JSON/print output.
- Consent-gated optional API route code for configured AI claim-splitting and published fact-check references; neither is configured by default.
- TRACE migrations `202611300001_trace_core`, `trace_url_validator_fix` and `trace_function_acl_hardening` are applied to the owner-selected shared Supabase project `appmint-556860` (`eporewwvgpfuzwmhpodv`). Schema inventory confirms all TRACE tables with RLS enabled, plus both the existing shared auth trigger and the TRACE profile trigger. The RPC ACL check confirmed `anon` cannot execute private save/moderation/helper functions; only exact-token and public-index report reads remain anon-executable. `is_safe_public_https_url` passed live SQL checks for public HTTPS, paths and port 443; HTTP, literal IPs, nonstandard ports and localhost were rejected. The schema is not dedicated to TRACE, shares `auth.users`, and has not received independent security review or full live RLS/Auth tests. CI also exercises selected migration behavior in an isolated PGlite fixture with a minimal `auth` shim.
- Local verification passes: `npm run typecheck`, `npm test` (30 tests), and `npm run build`. CI is configured to run the same checks. PGlite covers selected migration/RPC paths; this does not cover live Supabase, browser end-to-end behavior or deployment.

## Not done / not verified

- Vercel production deployment `dpl_7xsum5vy3fLUgGoDXqtquJEZXPMo` built commit `41c6f94516f0ac3cb111604972c69d0863534340`, reports READY, and has alias `https://trace-evidence-platform.vercel.app/`. The project reports `ssoProtection: all_except_custom_domains` and the deployment `public: false`, so public unauthenticated access has not been verified and may be gated by Vercel login.
- No live test users or end-to-end verification of cloud authentication/report persistence, public/unlisted sharing, correction/moderation workflows or account deletion.
- The shared `appmint` Auth `site_url` is now the TRACE Vercel alias and its redirect allowlist includes the alias. This is a global setting in a project shared by other apps.
- No AI or Google API keys configured; no provider request verified.
- No cloud storage bucket configured; no upload, OCR, malware scan, provenance/C2PA verification or arbitrary URL fetching.
- No distributed rate limit, audit/monitoring service, independent security audit or legal review.
- No custom domain or trademark clearance; the active URL is Vercel's generated project alias, whose anonymous accessibility is still unverified.

## Existing products and external resources

The existing EQUINOX application code is still present in the repository. TRACE uses the explicitly user-selected shared `appmint` Supabase backend and the existing Vercel project `trace-evidence-platform`; do not treat either as dedicated or production-audited. GitHub Pages serves only a static edition, while CI validates the full server build.
