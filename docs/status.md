# TRACE implementation status

**State:** shared Supabase backend is configured and the full Vercel production build is READY with an assigned alias. **Verified unauthenticated public TRACE URL:** none (Vercel protection remains enabled).

## Verified in this repository

- Next.js app router pages for investigation, methodology, privacy, terms, FAQ, about/founder, help/contact, auth, workspace, explore and shared reports.
- Browser-local claim extraction, HTTPS validation, upload signature checking, local SHA-256, report snapshot generation and JSON/print output.
- Consent-gated optional API route code for configured AI claim-splitting and published fact-check references; neither is configured by default.
- TRACE migrations `202611300001_trace_core`, `trace_url_validator_fix` and `trace_function_acl_hardening` are applied to the owner-selected shared Supabase project `appmint-556860` (`eporewwvgpfuzwmhpodv`). Schema inventory confirms all TRACE tables with RLS enabled, plus both the existing shared auth trigger and the TRACE profile trigger. The RPC ACL check confirmed `anon` cannot execute private save/moderation/helper functions; only exact-token and public-index report reads remain anon-executable. `is_safe_public_https_url` passed live SQL checks for public HTTPS, paths and port 443; HTTP, literal IPs, nonstandard ports and localhost were rejected. The schema is not dedicated to TRACE, shares `auth.users`, and has not received independent security review or full live RLS/Auth tests. CI also exercises selected migration behavior in an isolated PGlite fixture with a minimal `auth` shim.
- Local verification passes: `npm run typecheck`, `npm test` (30 tests), and `npm run build`. CI is configured to run the same checks. PGlite covers selected migration/RPC paths; this does not cover live Supabase, browser end-to-end behavior or deployment.

## Not done / not verified

- The Vercel production alias is `https://trace-evidence-platform.vercel.app/`. Deployment Protection is configured for non-custom domains (`ssoProtection: all_except_custom_domains`); public unauthenticated access has not been verified and may be gated by Vercel login.
- No live test users or end-to-end verification of cloud authentication/report persistence, public/unlisted sharing, correction/moderation workflows or a safe TRACE-only account-deletion process. The former shared-project `delete_my_account()` RPC deleted the caller's global `auth.users` identity. Migration 004 was applied as `trace_shared_auth_safety` (version `20261201044221`); live catalog checks confirm its trigger removal, profile RPC grants and fail-closed deletion ACL. The TRACE source removes the deletion control; an older deployment may still display it, but the live RPC cannot execute. No deletion RPC was invoked; the migration changed DDL only, with no intentional row changes. A full Supabase backup/export was not available through the connector.
- The shared `appmint` Auth `site_url` was last observed at the TRACE Vercel alias and its redirect allowlist includes the alias. This is a global setting in a project shared by other apps.
- The separate EQUINOX Supabase project `nullspace` has public SELECT and permissive direct INSERT policies on `equinox_rooms`/`equinox_accords`; anon/auth roles also have table-level grants. The room seal RPC stores client-supplied valuations in plaintext and does not verify participant identity or commitments. Realtime health reported `ACTIVE_HEALTHY` but also `db_connected: false` and `replication_connected: false`; no client subscription or live write was tested. See [security notes](security.md) for details.
- No AI or Google API keys configured; no provider request verified.
- No cloud storage bucket configured; no upload, OCR, malware scan, provenance/C2PA verification or arbitrary URL fetching.
- No distributed rate limit, audit/monitoring service, independent security audit or legal review.
- No custom domain or trademark clearance; the active URL is Vercel's generated project alias, whose anonymous accessibility is still unverified.

## Existing products and external resources

The existing EQUINOX components and `nullspace` client are still present in the repository, but no current `app/` route imports or mounts `EquinoxApp`; its exposure through the TRACE deployment is not established. TRACE uses the explicitly user-selected shared `appmint` Supabase backend and the existing Vercel project `trace-evidence-platform`; do not treat either as dedicated or production-audited. GitHub Pages serves only a static edition, while CI validates the full server build.
