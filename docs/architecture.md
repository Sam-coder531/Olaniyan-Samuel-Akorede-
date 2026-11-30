# TRACE architecture

## Investigation flow

1. A user chooses text, a URL/video link or a local image/PDF. Text submissions can be split into draft claim candidates using sentence boundaries. Users edit or replace each claim; no result is treated as fact.
2. Links are references only. Files are signature-checked and SHA-256 hashed locally; TRACE does not upload, parse, OCR or authenticate their content.
3. The investigator adds source references manually or explicitly opts into the optional published fact-check search. Sources are attached to a claim as supporting, contradicting or contextual references. Retrieved reviews and user-submitted sources remain unverified.
4. The user writes explanations and limitations and may leave assessments unverified, insufficient or not assessed. Factual conclusions require an explanation and citations in the UI and intended database RPC.
5. The user exports a JSON snapshot or print view. With TRACE's configured Supabase endpoint, the user can save privately or deliberately publish a public/unlisted version. The current endpoint is the explicitly owner-approved shared `appmint` project, not a dedicated TRACE database. The original submission is excluded from the public snapshot; source URL disclosure is opt-in.

## Application structure

- `app/`: Next.js App Router pages, public API routes, report links and metadata routes.
- `components/trace/`: landing page, investigation workflow, auth, workspace, public reports, feedback and moderation UI.
- `lib/trace/`: claim extraction, input validation, local draft parsing, report snapshot creation and Supabase clients.
- `lib/server/rate-limit.ts`: in-process best-effort throttling for optional API routes; not production distributed rate limiting.
- `supabase/migrations/`: TRACE schema and RPCs, applied to the user-selected shared `appmint` Supabase project. The project also serves other apps and shares its Auth users; see the deployment checklist. CI executes migrations in isolated PGlite with a minimal Supabase `auth` shim, which is not a live RLS integration test.

## Data flow and visibility

- Anonymous users can make local drafts without sending them to a backend.
- Authenticated Supabase reads use the publishable key and rely on database RLS. Cloud save is a single RPC that stores an investigation, claims, evidence rows and a report version transactionally.
- Shared report pages use an exact-token RPC; the public index should return only public reports. Unlisted pages are intended to be `noindex`. Private reports have no share token.
- Feedback and suggested corrections enter a pending queue and are not added to reports automatically. Moderators see and resolve queue items through role-checked RPCs.

The PGlite fixture covers selected save/version, public-token, sample owner-isolation, moderation and function-ACL behavior; it is not a full Supabase emulator. Live catalog checks confirmed TRACE RLS is enabled and the private RPCs are not executable by `anon`, while only the shared-report reads remain anon-executable. Cloud Auth, cross-account RLS isolation and report workflows remain unverified end to end.
