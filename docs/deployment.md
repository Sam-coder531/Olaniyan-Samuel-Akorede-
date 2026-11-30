# TRACE deployment checklist

## Deployment state

The repository's GitHub Pages URL serves only the static edition; it cannot provide the dynamic Next.js API routes or shared-report route. The existing Vercel project `trace-evidence-platform` is configured for TRACE, but no full production deployment has completed: an earlier Git integration error was followed by a GitHub API rate limit. There is no verified production alias yet. Do not present GitHub Pages as the full application.

## Build and host

- Use Node.js 22 or later.
- Use the existing Vercel project `trace-evidence-platform` or another explicitly reviewed Next.js host; do not configure `output: "export"` or serve only the static `out/` directory. Retry the Vercel deployment after GitHub's API rate limit clears, then verify the production build and alias.
- CI should run `npm ci --no-audit --no-fund`, `npm run typecheck`, `npm test` and `npm run build`.
- For a Node host, start the production build with `npm start` and route HTTPS traffic through the host's managed TLS/reverse proxy.
- Review host origin, CSP, redirect and authentication settings. Do not replace the repository's security headers with permissive defaults without review.

## Before enabling external services

1. The user explicitly selected shared Supabase project `appmint-556860` (`eporewwvgpfuzwmhpodv`, `us-east-1`) and authorized the additive TRACE schema. It is shared with other apps and uses the same `auth.users`; TRACE's signup trigger creates a profile for new users across this project. Do not silently move TRACE to another database. Revisit that choice only with explicit user approval.
2. Migrations `202611300001_trace_core`, `trace_url_validator_fix` and `trace_function_acl_hardening` are applied. The tables, RLS flags, functions, and signup triggers were confirmed in the live catalog; private RPCs are not executable by `anon`, while exact-token/public-index report reads are. The URL validator accepted public HTTPS, paths and port 443, and rejected HTTP, IP literals, localhost and nonstandard ports. This is not a substitute for independent cross-user RLS, anonymous-access, report-token, deletion and moderation tests; CI runs selected flows in isolated PGlite.
3. Vercel variables `NEXT_PUBLIC_TRACE_SUPABASE_URL` and `NEXT_PUBLIC_TRACE_SUPABASE_PUBLISHABLE_KEY` are configured for production, preview and development. Do not expose a service-role key; this app does not require one in browser code.
4. Update Supabase Auth `site_url` and allowed redirect URLs only after a production HTTPS origin/alias is verified. The current site URL is still the previous Arena default. Configure email delivery, CAPTCHA, recovery behavior and abuse controls.
5. Assign moderator/admin roles manually after identity verification. Do not add a browser role-assignment endpoint.
6. Leave AI and fact-check search unconfigured until provider terms, data region, retention, consent language, model selection and failure behavior have been approved. Keep all provider keys server-only.
7. The required Supabase URL and publishable key are already set in Vercel's production, preview and development environments. Redeploy the full app so the variables take effect, then verify that unsupported or failed integrations return an explicit error, not simulated results.
8. Optional cloud file storage is not configured. If needed, explicitly create a private Supabase Storage bucket with owner-only policies and upload limits; do not make uploaded evidence public by default.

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
