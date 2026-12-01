# TRACE security notes and limitations

This document describes design intent, not a completed security audit. No security guarantee is made until the controls below are exercised against the actual deployment and database.

## Current trust boundaries

- **Browser-only drafts:** Drafts live in `localStorage` on the current browser profile. They are not encrypted by TRACE and should not be treated as a secure vault. The UI lets a user clear them. Local storage is schema-checked before rendering, and stored evidence links must pass the HTTPS validator.
- **Submitted text and files:** Text stays local unless the user explicitly opts into the configured AI provider or signs in and chooses cloud save. Selected JPEG, PNG, WebP or PDF files are signature-checked and hashed in the browser (10 MB maximum); bytes are not uploaded, persisted or scanned. No OCR, C2PA or authenticity claim is made.
- **Submitted URLs:** TRACE stores links as references and does not fetch them or follow redirects. Client and SQL checks restrict saved evidence URLs to HTTPS public-looking hostnames, reject credentials/IP literals/local suffixes and restrict ports. Because TRACE does not dereference URLs, DNS/IP-range checks are not performed. Revisit the policy before adding a URL fetcher.
- **Optional AI:** The server route requires explicit client consent, caps request bodies at 32 KiB and claim text at 6,000 characters, reads only server-side credentials, uses a timeout, and asks for claim suggestions without verdicts or private reasoning. Provider availability, privacy, retention, policy compliance and production abuse controls are not verified.
- **Optional fact-check search:** The route caps request bodies at 8 KiB and claim text at 1,000 characters, then sends only the selected claim after consent to a fixed Google Fact Check Tools endpoint. Returned reviews are shown as unverified references. API-key presence is not a functional test.
- **Cloud data:** The browser uses only a Supabase publishable key. Cloud writes go through a narrowly-scoped `save_investigation` RPC; table RLS is intended to scope records to owners. Public access is intended to be limited to exact-token and public-index RPCs. The migration is applied to the owner-selected shared `appmint` project; its tables, functions, validator behavior and auth trigger were confirmed live. CI runs selected save/version, sample cross-user investigation isolation, exact-token, community and moderation flows in an isolated PGlite fixture with a minimal `auth` shim. Neither those checks nor the catalog inspection verify every live policy or Supabase Auth behavior; independent security and cross-user integration testing remain necessary.
- **Shared reports:** The server validates the shared-report RPC shape before rendering. The SQL save RPC is intended to accept only a bounded snapshot and strip/deny extra fields; verify this directly against a disposable live database before relying on it.
- **Admin and moderation:** Role checks are database functions. Staff role assignment is manual. Moderation actions write audit records. No automatic account suspension or content takedown system exists.

## Rate limiting and operations

`lib/server/rate-limit.ts` is an in-memory, best-effort per-process limiter. It is not shared across instances, can reset on restart and depends on host-provided request IP headers. It is not sufficient production abuse protection. Configure a trusted distributed rate limiter, CAPTCHA, request monitoring, durable logs, alerting, quotas and provider-side limits before launch.

There is no cloud file storage, malware scanning, content OCR, C2PA verifier, automated source fetcher, distributed job queue or production analytics service. `/api/health` reports configuration presence, not end-to-end health.

## Required verification

Before production, run automated tests that prove:

- RLS isolation for two authenticated test users and anonymous users across every table and RPC.
- Public/unlisted/private report visibility, token rotation/revocation, noindex behavior and absence of private submission/file metadata in every public response.
- Role escalation is impossible through browser SQL/RPC calls; staff actions are auditable.
- Account deletion removes or lawfully retains the intended records.
- URL validators, rate limits, provider consent and timeouts hold under adversarial inputs.
- Security headers and CSP work with the actual deployment host and do not break preview or authentication flows.

The repository tests cover pure claim, URL/upload signature, local-draft and report-snapshot logic, plus selected migration/RPC behavior in PGlite. They do not prove the full database security model, Supabase-specific behavior, external integration behavior or production readiness.
