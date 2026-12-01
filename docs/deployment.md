# TRACE deployment checklist

## Deployment state

The full server-capable Next.js build is deployed to the existing Vercel project `trace-evidence-platform`. Deployment `dpl_7xsum5vy3fLUgGoDXqtquJEZXPMo` built main commit `41c6f94516f0ac3cb111604972c69d0863534340`; Vercel reports READY and assigned the production alias [https://trace-evidence-platform.vercel.app/](https://trace-evidence-platform.vercel.app/). The build contains `/api/health`, other API routes, and the dynamic `/r/[token]` report route. However, the deployment record says `public: false` and the project has `ssoProtection: all_except_custom_domains`, so anonymous public access is not verified and may require Vercel login. The GitHub Pages URL serves only a separate static edition and cannot provide the dynamic API/report behavior; do not present Pages as the full application.

## Build and host

- Use Node.js 22 or later.
- Use the existing Vercel project `trace-evidence-platform` for the full app; do not configure `output: "export"` or serve only the static `out/` directory. The production build and alias are now READY. Resolve the project's Deployment Protection setting or add an owner-approved custom domain before claiming public access.
- CI should run `npm ci --no-audit --no-fund`, `npm run typecheck`, `npm test` and `npm run build`.
- For a Node host, start the production build with `npm start` and route HTTPS traffic through the host's managed TLS/reverse proxy.
- Review host origin, CSP, redirect and authentication settings. Do not replace the repository's security headers with permissive defaults without review.

## Before enabling external services

1. The user explicitly selected shared Supabase project `appmint-556860` (`eporewwvgpfuzwmhpodv`, `us-east-1`) and authorized the additive TRACE schema. It is shared with other apps and uses the same `auth.users`; migration 004 has removed TRACE's project-wide signup trigger. Do not silently move TRACE to another database. Revisit that choice only with explicit user approval.
2. Migrations `202611300001_trace_core`, `trace_url_validator_fix` and `trace_function_acl_hardening` are applied. Migration `20261201044221_trace_shared_auth_safety.sql` was applied to `appmint-556860` as `trace_shared_auth_safety` (version `20261201044221`). Read-only catalog verification confirmed the Auth trigger and old trigger function are absent, `ensure_my_trace_profile()` is executable only by `authenticated`, and `delete_my_account()` is fail-closed with no `anon`/`authenticated`/`service_role` execution privilege. The migration was DDL-only and did not intentionally modify rows; the Supabase connector provided no full-project backup/export operation. The TRACE source removes its self-service deletion UI; an older deployment may still show that control, but the RPC fails closed. Do not invoke the deletion RPC; a TRACE-only deletion workflow is not implemented. The URL validator accepted public HTTPS, paths and port 443, and rejected HTTP, IP literals, localhost and nonstandard ports. This is not a substitute for independent cross-user RLS, anonymous-access, report-token, deletion and moderation tests; CI runs selected flows in isolated PGlite.
3. Vercel variables `NEXT_PUBLIC_TRACE_SUPABASE_URL` and `NEXT_PUBLIC_TRACE_SUPABASE_PUBLISHABLE_KEY` are configured for production, preview and development. Do not expose a service-role key; this app does not require one in browser code.
4. Supabase Auth `site_url` now points to `https://trace-evidence-platform.vercel.app/`, and that origin was appended to the redirect allowlist while preserving existing entries. Because this is a shared Auth project, changing the global default `site_url` may affect other apps that rely on it. Configure email delivery, CAPTCHA, recovery behavior and abuse controls.
5. Assign moderator/admin roles manually after identity verification. Do not add a browser role-assignment endpoint.
6. Leave AI and fact-check search unconfigured until provider terms, data region, retention, consent language, model selection and failure behavior have been approved. Keep all provider keys server-only.
7. `NEXT_PUBLIC_TRACE_SUPABASE_URL`, `NEXT_PUBLIC_TRACE_SUPABASE_PUBLISHABLE_KEY` and `NEXT_PUBLIC_SITE_URL` are set in Vercel's production, preview and development environments. The latest production deployment includes them and reports READY. Verify live signup, recovery and database workflows once public access is resolved; unsupported or failed integrations must return explicit errors, not simulated results.
8. Optional cloud file storage is not configured. If needed, explicitly create a private Supabase Storage bucket with owner-only policies and upload limits; do not make uploaded evidence public by default.

## Staging acceptance checks

- Sign up, email confirmation, login, logout, password recovery and password update.
- User A cannot read, update or delete User B's private data; anonymous clients cannot query private tables.
- Private reports never resolve through a public token. Unlisted tokens are not listed/indexed; public reports are listable. Changing to private revokes previous tokens.
- The published JSON contains only the report snapshot, not the original submission or private file metadata.
- Corrections create a new version with a visible note; community suggestions remain pending until staff review and do not publish automatically.
- Keep self-service deletion disabled until a reviewed TRACE-only deletion workflow and retention policy are implemented. Never delete the shared Supabase `auth.users` identity as a TRACE-only operation; the currently installed RPC is unsafe for this shared project.
- Test API consent, rate limiting, provider failures, long inputs, upload signature mismatch, public URL validation, mobile layout, keyboard access, reduced motion, error states and security headers.
- Complete a qualified security review and legal/privacy review before accepting public submissions.

## Domain and launch

TRACE is a provisional product name; no trademark clearance is claimed. `NEXT_PUBLIC_SITE_URL` currently uses Vercel's generated alias `https://trace-evidence-platform.vercel.app/`. If an owner-approved custom domain is selected after trademark/domain checks, update the Vercel variable and Supabase redirect allowlist accordingly. Publish the final privacy notice, terms, contact channel and data-retention commitments before accepting public submissions.
