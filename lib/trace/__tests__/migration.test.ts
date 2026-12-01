import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { resolve } from "node:path";
import test from "node:test";
import { PGlite } from "@electric-sql/pglite";

const ownerId = "4b0b64f5-dc9e-498d-97ef-b6661836901a";
const otherUserId = "e5a84210-8be4-4f38-82ab-9dd9128ef456";
const claimText = "A testable statement is here.";
const createdAt = "2026-11-30T00:00:00.000Z";
const baseLimitations = [
  "TRACE does not automatically determine whether a claim is true. The assessment shown is the investigator's stated conclusion based on the material in this report.",
  "Sources added by a user or returned by a retrieval service are not independently verified by TRACE unless the report explicitly says so.",
  "No provenance credential or C2PA validation was performed for this report. Missing metadata would not prove that media is inauthentic.",
  "This report may omit relevant context, inaccessible sources or later corrections. Re-check the cited material before relying on it.",
];
const citation = {
  title: "A primary source",
  url: "https://example.org/source",
  publisher: "Publisher not supplied",
  publishedAt: null,
  relationship: "supports",
  excerpt: "An attributed source excerpt.",
  origin: "user_submitted",
  reviewStatus: "unverified",
};
const evidence = [{
  claim_index: 0,
  title: citation.title,
  url: citation.url,
  publisher: citation.publisher,
  published_at: null,
  excerpt: citation.excerpt,
  relation: citation.relationship,
  origin: "user_submitted",
}];
const claims = [{
  text: claimText,
  assessment: "supported",
  explanation: "The cited record supports this limited statement.",
}];

function reportContent(updatedAt: string) {
  return {
    schemaVersion: 1,
    title: "A headline claim",
    summary: "The cited record supports this limited statement.",
    overallAssessment: "supported",
    overallExplanation: "One cited source supports this limited conclusion.",
    submissionType: "text",
    sourceUrl: null,
    claims: [{ ...claims[0], citations: [citation] }],
    limitations: baseLimitations,
    methodology: "Claims are user-reviewed. Evidence is shown with its supplied or retrieved origin and is not silently promoted to verified fact. No automated truth score is produced. TRACE keeps the investigator's assessment distinct from what each cited source reports.",
    provenance: {
      status: "not_inspected",
      explanation: "No file was uploaded for server-side inspection. C2PA credentials, metadata consistency and media authenticity were not assessed.",
    },
    timeline: [
      { label: "Investigation draft created", timestamp: createdAt, note: "Timestamp recorded by the submitting device; not independently authenticated." },
      { label: "Report last updated", timestamp: updatedAt, note: "Timestamp generated when this report snapshot was prepared." },
    ],
    createdAt,
    updatedAt,
    authorLabel: "TRACE investigator",
  };
}

test("TRACE migration executes in an isolated PostgreSQL-compatible fixture and protects report workflows", async () => {
  const database = new PGlite();
  try {
    await database.exec(`
      create role anon;
      create role authenticated;
      create role service_role;
      alter default privileges in schema public grant execute on functions to anon, authenticated;
      create schema auth;
      create table auth.users (
        id uuid primary key,
        raw_user_meta_data jsonb not null default '{}'::jsonb
      );
      create function auth.uid() returns uuid language sql stable as $$
        select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid
      $$;
    `);

    const migration = await readFile(resolve(process.cwd(), "supabase/migrations/202611300001_trace_core.sql"), "utf8");
    const urlValidatorFix = await readFile(resolve(process.cwd(), "supabase/migrations/202611300002_trace_url_validator_fix.sql"), "utf8");
    const functionAclHardening = await readFile(resolve(process.cwd(), "supabase/migrations/202611300003_trace_function_acl_hardening.sql"), "utf8");
    const sharedAuthSafety = await readFile(resolve(process.cwd(), "supabase/migrations/20261201044221_trace_shared_auth_safety.sql"), "utf8");
    await database.exec(migration);
    await database.exec(urlValidatorFix);
    await database.exec(functionAclHardening);
    await database.exec(sharedAuthSafety);
    // Re-running all migrations checks policy, trigger, grant and validator idempotency.
    await database.exec(migration);
    await database.exec(urlValidatorFix);
    await database.exec(functionAclHardening);
    await database.exec(sharedAuthSafety);

    const functionPrivileges = await database.query<{
      anonCanSave: boolean;
      anonCanModerate: boolean;
      anonCanReadShared: boolean;
      authenticatedCanSave: boolean;
      anonCanEnsureProfile: boolean;
      authenticatedCanEnsureProfile: boolean;
      anonCanDeleteAccount: boolean;
      authenticatedCanDeleteAccount: boolean;
      serviceRoleCanDeleteAccount: boolean;
      traceSignupTriggerExists: boolean;
      signupTriggerFunctionExists: boolean;
    }>(`
      select
        has_function_privilege('anon', 'public.save_investigation(uuid, text, text, text, text, jsonb, jsonb, jsonb, jsonb, text, text)', 'execute') as "anonCanSave",
        has_function_privilege('anon', 'public.get_moderation_queue(integer)', 'execute') as "anonCanModerate",
        has_function_privilege('anon', 'public.get_shared_report(uuid)', 'execute') as "anonCanReadShared",
        has_function_privilege('authenticated', 'public.save_investigation(uuid, text, text, text, text, jsonb, jsonb, jsonb, jsonb, text, text)', 'execute') as "authenticatedCanSave",
        has_function_privilege('anon', 'public.ensure_my_trace_profile()', 'execute') as "anonCanEnsureProfile",
        has_function_privilege('authenticated', 'public.ensure_my_trace_profile()', 'execute') as "authenticatedCanEnsureProfile",
        has_function_privilege('anon', 'public.delete_my_account()', 'execute') as "anonCanDeleteAccount",
        has_function_privilege('authenticated', 'public.delete_my_account()', 'execute') as "authenticatedCanDeleteAccount",
        has_function_privilege('service_role', 'public.delete_my_account()', 'execute') as "serviceRoleCanDeleteAccount",
        exists (select 1 from pg_trigger where tgname = 'trace_auth_user_profile' and not tgisinternal) as "traceSignupTriggerExists",
        exists (select 1 from pg_proc p join pg_namespace n on n.oid = p.pronamespace where n.nspname = 'public' and p.proname = 'create_trace_profile_after_signup') as "signupTriggerFunctionExists"
    `);
    assert.deepEqual(functionPrivileges.rows[0], {
      anonCanSave: false,
      anonCanModerate: false,
      anonCanReadShared: true,
      authenticatedCanSave: true,
      anonCanEnsureProfile: false,
      authenticatedCanEnsureProfile: true,
      anonCanDeleteAccount: false,
      authenticatedCanDeleteAccount: false,
      serviceRoleCanDeleteAccount: false,
      traceSignupTriggerExists: false,
      signupTriggerFunctionExists: false,
    });

    const urlChecks = await database.query<{ url: string; accepted: boolean }>(`
      select url, public.is_safe_public_https_url(url) as accepted
      from (values
        ('https://example.org/path'),
        ('https://example.org:443/path'),
        ('https://example.org/with spaces'),
        ('http://example.org/'),
        ('https://user:pass@example.org/'),
        ('https://localhost/'),
        ('https://127.0.0.1/'),
        ('https://2130706433/'),
        ('https://[::1]/'),
        ('https://example.org:8443/')
      ) as urls(url)
    `);
    assert.deepEqual(urlChecks.rows.map(({ accepted }) => accepted), [true, true, false, false, false, false, false, false, false, false]);

    await database.query("insert into auth.users (id, raw_user_meta_data) values ($1, $2), ($3, $4)", [
      ownerId,
      { display_name: "TRACE reviewer" },
      otherUserId,
      {},
    ]);
    const profilesBeforeUse = await database.query<{ count: number }>("select count(*)::integer as count from public.profiles");
    assert.equal(profilesBeforeUse.rows[0].count, 0, "TRACE does not create rows for every signup in shared auth.users");
    await database.query("insert into public.user_roles (user_id, role, assigned_by) values ($1, 'moderator', $1), ($1, 'admin', $1)", [ownerId]);
    await database.exec("set role authenticated");
    await database.query("select set_config('request.jwt.claim.sub', $1, false)", [ownerId]);
    await assert.rejects(database.query("select public.delete_my_account()"), /permission denied/i);

    const ensuredProfile = await database.query<{ profile: { display_name: string; locale: string } }>(
      "select public.ensure_my_trace_profile() as profile",
    );
    assert.deepEqual(ensuredProfile.rows[0].profile, { display_name: "TRACE reviewer", locale: "en" });
    const ownerProfileCount = await database.query<{ count: number }>("select count(*)::integer as count from public.profiles where id = $1", [ownerId]);
    assert.equal(ownerProfileCount.rows[0].count, 1);

    await database.exec("reset role");
    await assert.rejects(database.query("select public.delete_my_account()"), /Self-service deletion is disabled while Auth is shared/i);
    await database.exec("set role authenticated");
    await database.query("select set_config('request.jwt.claim.sub', $1, false)", [ownerId]);

    const initialContent = reportContent(createdAt);
    const initial = await database.query<{ result: { investigation_id: string; report_id: string; share_token: string; version: number } }>(
      "select public.save_investigation($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11) as result",
      [null, initialContent.title, "text", claimText, null, {}, claims, evidence, initialContent, "public", "Initial report version."],
    );
    const firstVersion = initial.rows[0].result;
    assert.equal(firstVersion.version, 1);

    const ownedRows = await database.query<{ count: number }>("select count(*)::integer as count from public.investigations");
    assert.equal(ownedRows.rows[0].count, 1);
    const profile = await database.query<{ id: string }>("select id from public.profiles where id = $1", [ownerId]);
    assert.equal(profile.rows[0].id, ownerId);

    await database.query("select set_config('request.jwt.claim.sub', $1, false)", [otherUserId]);
    const otherRows = await database.query<{ count: number }>("select count(*)::integer as count from public.investigations");
    assert.equal(otherRows.rows[0].count, 0, "RLS hides another account's investigations");
    await assert.rejects(
      database.query(
        "select public.save_investigation($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)",
        [firstVersion.investigation_id, initialContent.title, "text", claimText, null, {}, claims, evidence, initialContent, "public", "Unauthorized update."],
      ),
      /not owned by this account/i,
    );
    await database.query("select set_config('request.jwt.claim.sub', $1, false)", [ownerId]);

    await assert.rejects(
      database.query(
        "select public.save_investigation($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)",
        [firstVersion.investigation_id, initialContent.title, "text", claimText, null, {}, claims, evidence, initialContent, "public", "  \n  "],
      ),
      /correction or update note is required/i,
    );

    const updatedAt = "2026-11-30T00:01:00.000Z";
    const updatedContent = reportContent(updatedAt);
    const updated = await database.query<{ result: { report_id: string; share_token: string; version: number } }>(
      "select public.save_investigation($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11) as result",
      [firstVersion.investigation_id, updatedContent.title, "text", claimText, null, {}, claims, evidence, updatedContent, "public", "Added context after follow-up review."],
    );
    const secondVersion = updated.rows[0].result;
    assert.equal(secondVersion.version, 2);
    assert.equal(secondVersion.share_token, firstVersion.share_token, "a continuing shared report keeps its exact share token");

    await database.exec("set role anon");
    const shared = await database.query<{ result: { version: number; correction_note: string; content: { claims: Array<{ citations: unknown[] }> }; history: Array<{ version: number }> } }>(
      "select public.get_shared_report($1) as result",
      [secondVersion.share_token],
    );
    assert.equal(shared.rows[0].result.version, 2);
    assert.equal(shared.rows[0].result.correction_note, "Added context after follow-up review.");
    assert.equal(shared.rows[0].result.content.claims[0].citations.length, 1);
    assert.deepEqual(shared.rows[0].result.history.map((entry) => entry.version), [1]);
    const publicReports = await database.query("select * from public.list_public_reports(40)");
    assert.equal(publicReports.rows.length, 1);
    await database.exec("reset role");
    await database.exec("set role authenticated");

    const community = await database.query<{ id: string }>(`
      insert into public.community_submissions (submitted_by, share_token, kind, title, content, source_url)
      values ($1, $2, 'source_suggestion', 'A source to review', 'Please consider this primary source.', 'https://example.org/source')
      returning id
    `, [ownerId, secondVersion.share_token]);
    const communityQueue = await database.query("select * from public.get_community_submission_queue(50)");
    assert.equal(communityQueue.rows.length, 1);
    const communityResolution = await database.query<{ result: boolean }>(
      "select public.resolve_community_submission($1, 'accepted', 'Reviewed without automatic publication.') as result",
      [community.rows[0].id],
    );
    assert.equal(communityResolution.rows[0].result, true);

    const moderation = await database.query<{ id: string }>(`
      insert into public.moderation_reports (reported_by, report_id, share_token, reason)
      values ($1, $2, $3, 'Please review this report.')
      returning id
    `, [ownerId, secondVersion.report_id, secondVersion.share_token]);
    const moderationQueue = await database.query("select * from public.get_moderation_queue(50)");
    assert.equal(moderationQueue.rows.length, 1);
    const moderationResolution = await database.query<{ result: boolean }>(
      "select public.resolve_moderation_report($1, 'resolved', 'Reviewed.') as result",
      [moderation.rows[0].id],
    );
    assert.equal(moderationResolution.rows[0].result, true);

    const metrics = await database.query<{ result: { registered_users: number; pending_community_submissions: number; pending_moderation_reports: number } }>(
      "select public.get_admin_dashboard_metrics() as result",
    );
    assert.equal(metrics.rows[0].result.registered_users, 2);
    assert.equal(metrics.rows[0].result.pending_community_submissions, 0);
    assert.equal(metrics.rows[0].result.pending_moderation_reports, 0);
  } finally {
    await database.close();
  }
});
