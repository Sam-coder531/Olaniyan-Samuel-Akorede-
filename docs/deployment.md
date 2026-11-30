# TRACE deployment checklist

## Deployment state

TRACE has not been deployed as a public application. The existing connected Vercel project was not changed, and this repository does not claim that its previous deployment is TRACE. GitHub Pages cannot serve the dynamic Next.js API routes and shared-report route used here; the previous Pages publishing workflow was replaced with validation-only CI.

## Build and host

- Use Node.js 22 or later.
- Use a Next.js-capable host or Node.js runtime; do not configure `output: "export"` or serve only the static `out/` directory.
- CI should run `npm ci --no-audit --no-fund`, `npm run typecheck`, `npm test` and `npm run build`.
- For a Node host, start the production build with `npm start` and route HTTPS traffic through the host's managed TLS/reverse proxy.
- Review host origin, CSP, redirect and authentication settings. Do not replace the repository's security headers with permissive defaults without review.

## Before enabling external services

1. Select a new or dedicated TRACE Supabase project. Verify ownership, region, billing and retention. Never apply the migration to an unrelated shared product database.
2. Review `supabase/migrations/202611300001_trace_core.sql`, test it against a disposable empty Supabase project, and run independent cross-user RLS, anonymous-access, report-token, deletion and moderation tests. CI also executes the migration twice and exercises selected RPC flows in isolated PGlite with a minimal auth shim; the SQL has not been applied to Supabase or live-validated.
3. Configure `NEXT_PUBLIC_TRACE_SUPABASE_URL` and `NEXT_PUBLIC_TRACE_SUPABASE_PUBLISHABLE_KEY` only after review. Do not expose a service-role key; this app does not require one in browser code.
4. Configure Supabase Auth email delivery, allowed redirect URLs, CAPTCHA, recovery behavior and provider-side abuse controls for the final HTTPS origin.
5. Assign moderator/admin roles manually after identity verification. Do not add a browser role-assignment endpoint.
6. Leave AI and fact-check search unconfigured until provider terms, data region, retention, consent language, model selection and failure behavior have been approved. Keep all provider keys server-only.
7. Verify that unsupported or failed integrations return an explicit error, not simulated results.

## Staging acceptance checks

- Sign up, email confirmation, login, logout, password recovery and password update.
- User A cannot read, update or delete User B's private data; anonymous clients cannot query private tables.
- Private reports never resolve through a public token. Unlisted tokens are not listed/indexed; public reports are listable. Changing to private revokes previous tokens.
- The published JSON contains only the report snapshot, not the original submission or private file metadata.
- Corrections create a new version with a visible note; community suggestions remain pending until staff review and do not publish automatically.
- Account deletion and cascading data removal work as described; audit retention is reviewed.
- Test API consent, rate limiting, provider failures, long inputs, upload signature mismatch, public URL validation, mobile layout, keyboard access, reduced motion, error states and security headers.
- Complete a qualified security review and legal/privacy review before accepting public submissions.

## Domain and launch

TRACE is a provisional product name. Do trademark and domain checks before selecting a production hostname. Set `NEXT_PUBLIC_SITE_URL` only after the hostname is final and HTTPS works. Publish the final privacy notice, terms, contact channel and data-retention commitments before launch.
