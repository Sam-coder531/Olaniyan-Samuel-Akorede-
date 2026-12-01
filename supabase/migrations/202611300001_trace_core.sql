-- TRACE core schema, versioned and additive; designed for an isolated TRACE project.
-- For this deployment, the owner explicitly approved additive application to shared appmint.
-- The signup trigger creates TRACE profiles for new auth.users in that shared project.
-- Review the target schema, auth triggers, security and backup before applying elsewhere.

-- gen_random_uuid() is provided by PostgreSQL 13+; no optional extension is required.
create or replace function public.is_safe_public_https_url(p_url text)
returns boolean
language plpgsql
immutable
set search_path = ''
as $$
declare
  v_rest text;
  v_authority text;
  v_host text;
  v_port text;
begin
  if p_url is null or char_length(p_url) > 2048 or p_url !~* '^https://' or p_url ~ '[[:space:]]' then
    return false;
  end if;
  v_rest := substr(p_url, 9);
  v_authority := split_part(split_part(split_part(v_rest, '/', 1), '?', 1), '#', 1);
  if position('@' in v_authority) > 0 then return false; end if;
  if v_authority ~ ':[0-9]+$' then
    v_port := split_part(v_authority, ':', 2);
    if v_port <> '443' then return false; end if;
    v_authority := left(v_authority, char_length(v_authority) - char_length(v_port) - 1);
  elsif position(':' in v_authority) > 0 then
    return false; -- IP literals, including IPv6, are not accepted.
  end if;
  v_host := lower(trim(trailing '.' from v_authority));
  if v_host = '' or position('.' in v_host) = 0 then return false; end if;
  if v_host ~ '^([0-9]{1,3}[.]){3}[0-9]{1,3}$' or v_host ~ '^[0-9.]+$' then return false; end if;
  if v_host !~ '^[a-z0-9.-]+$' or v_host like '%..%' then return false; end if;
  if v_host = 'localhost' or v_host = 'localhost.localdomain' or v_host = 'metadata.google.internal'
     or v_host like '%.localhost' or v_host like '%.local' or v_host like '%.internal'
     or v_host like '%.lan' or v_host like '%.home.arpa' then return false; end if;
  return true;
end;
$$;

create table if not exists public.profiles (
  id uuid primary key references auth.users (id) on delete cascade,
  display_name text not null default '' check (char_length(display_name) <= 80),
  locale text not null default 'en' check (char_length(locale) <= 20),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- Roles are never writable by a browser client. Assign staff roles manually after identity review.
create table if not exists public.user_roles (
  user_id uuid not null references auth.users (id) on delete cascade,
  role text not null check (role in ('moderator', 'admin')),
  assigned_by uuid references auth.users (id) on delete set null,
  created_at timestamptz not null default now(),
  primary key (user_id, role)
);

create table if not exists public.investigations (
  id uuid primary key default pg_catalog.gen_random_uuid(),
  owner_id uuid not null references auth.users (id) on delete cascade,
  title text not null check (char_length(title) between 3 and 140),
  submission_type text not null check (submission_type in ('text', 'url', 'image', 'document', 'video')),
  submission_text text check (submission_text is null or char_length(submission_text) <= 20000),
  source_url text check (source_url is null or public.is_safe_public_https_url(source_url)),
  source_metadata jsonb not null default '{}'::jsonb check (pg_column_size(source_metadata) <= 4096),
  status text not null default 'draft' check (status in ('draft', 'submitted', 'researching', 'report_ready', 'failed')),
  visibility text not null default 'private' check (visibility in ('private', 'unlisted', 'public')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.investigation_claims (
  id uuid primary key default pg_catalog.gen_random_uuid(),
  investigation_id uuid not null references public.investigations (id) on delete cascade,
  position smallint not null check (position between 1 and 12),
  claim_text text not null check (char_length(claim_text) between 1 and 2000),
  assessment text not null default 'not_assessed' check (assessment in ('supported', 'contradicted', 'partial', 'misleading', 'unverified', 'insufficient', 'not_assessed')),
  explanation text not null default '' check (char_length(explanation) <= 1200),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (investigation_id, position),
  unique (id, investigation_id)
);

create table if not exists public.evidence_sources (
  id uuid primary key default pg_catalog.gen_random_uuid(),
  investigation_id uuid not null references public.investigations (id) on delete cascade,
  url text not null check (public.is_safe_public_https_url(url)),
  title text not null check (char_length(title) between 1 and 400),
  publisher text not null default '' check (char_length(publisher) <= 200),
  published_at timestamptz,
  retrieval_method text not null default 'user_submitted' check (retrieval_method in ('user_submitted', 'google_factcheck_api')),
  review_status text not null default 'unverified' check (review_status in ('unverified', 'reviewed_by_human')),
  created_at timestamptz not null default now(),
  unique (id, investigation_id)
);

create table if not exists public.evidence_items (
  id uuid primary key default pg_catalog.gen_random_uuid(),
  investigation_id uuid not null references public.investigations (id) on delete cascade,
  claim_id uuid not null,
  source_id uuid not null,
  relationship text not null check (relationship in ('supports', 'contradicts', 'context')),
  excerpt text not null default '' check (char_length(excerpt) <= 1500),
  created_at timestamptz not null default now(),
  foreign key (claim_id, investigation_id) references public.investigation_claims (id, investigation_id) on delete cascade,
  foreign key (source_id, investigation_id) references public.evidence_sources (id, investigation_id) on delete cascade
);

create table if not exists public.provenance_results (
  id uuid primary key default pg_catalog.gen_random_uuid(),
  investigation_id uuid not null references public.investigations (id) on delete cascade,
  status text not null check (status in ('present', 'absent', 'invalid', 'unavailable', 'not_inspected')),
  method text not null check (char_length(method) <= 120),
  findings jsonb not null default '{}'::jsonb check (pg_column_size(findings) <= 16384),
  created_at timestamptz not null default now()
);

create table if not exists public.investigation_events (
  id uuid primary key default pg_catalog.gen_random_uuid(),
  investigation_id uuid not null references public.investigations (id) on delete cascade,
  actor_id uuid references auth.users (id) on delete set null,
  event_type text not null check (event_type in ('created', 'updated', 'report_saved', 'visibility_changed', 'deleted')),
  details jsonb not null default '{}'::jsonb check (pg_column_size(details) <= 4096),
  created_at timestamptz not null default now()
);

create table if not exists public.investigation_reports (
  id uuid primary key default pg_catalog.gen_random_uuid(),
  investigation_id uuid not null references public.investigations (id) on delete cascade,
  owner_id uuid not null references auth.users (id) on delete cascade,
  version integer not null check (version > 0),
  visibility text not null check (visibility in ('private', 'unlisted', 'public')),
  share_token uuid,
  report_content jsonb not null check (jsonb_typeof(report_content) = 'object' and pg_column_size(report_content) <= 100000),
  correction_note text not null default '' check (char_length(correction_note) <= 1000),
  is_current boolean not null default true,
  published_at timestamptz,
  created_at timestamptz not null default now(),
  unique (investigation_id, version),
  check ((visibility = 'private' and share_token is null) or visibility in ('unlisted', 'public'))
);

create unique index if not exists investigation_reports_active_share_token_uidx
  on public.investigation_reports (share_token) where share_token is not null;
create unique index if not exists investigation_reports_one_current_uidx
  on public.investigation_reports (investigation_id) where is_current;

create table if not exists public.report_permissions (
  report_id uuid not null references public.investigation_reports (id) on delete cascade,
  user_id uuid not null references auth.users (id) on delete cascade,
  permission text not null check (permission in ('read', 'comment')),
  granted_by uuid not null references auth.users (id) on delete cascade,
  created_at timestamptz not null default now(),
  primary key (report_id, user_id)
);

create table if not exists public.saved_investigations (
  user_id uuid not null references auth.users (id) on delete cascade,
  investigation_id uuid not null references public.investigations (id) on delete cascade,
  created_at timestamptz not null default now(),
  primary key (user_id, investigation_id)
);

create table if not exists public.saved_reports (
  id uuid primary key default pg_catalog.gen_random_uuid(),
  user_id uuid not null references auth.users (id) on delete cascade,
  share_token uuid not null,
  title text not null check (char_length(title) between 1 and 240),
  created_at timestamptz not null default now(),
  unique (user_id, share_token)
);

create table if not exists public.community_submissions (
  id uuid primary key default pg_catalog.gen_random_uuid(),
  submitted_by uuid not null references auth.users (id) on delete cascade,
  share_token uuid not null,
  kind text not null check (kind in ('source_suggestion', 'correction')),
  title text not null check (char_length(title) between 1 and 240),
  content text not null default '' check (char_length(content) <= 2000),
  source_url text check (source_url is null or public.is_safe_public_https_url(source_url)),
  status text not null default 'pending' check (status in ('pending', 'under_review', 'accepted', 'rejected')),
  reviewed_by uuid references auth.users (id) on delete set null,
  reviewed_at timestamptz,
  created_at timestamptz not null default now()
);

create table if not exists public.moderation_reports (
  id uuid primary key default pg_catalog.gen_random_uuid(),
  reported_by uuid not null references auth.users (id) on delete cascade,
  report_id uuid references public.investigation_reports (id) on delete set null,
  share_token uuid not null,
  reason text not null check (char_length(reason) between 12 and 1000),
  status text not null default 'pending' check (status in ('pending', 'under_review', 'resolved', 'dismissed')),
  reviewed_by uuid references auth.users (id) on delete set null,
  resolution_note text not null default '' check (char_length(resolution_note) <= 1000),
  reviewed_at timestamptz,
  created_at timestamptz not null default now()
);

create table if not exists public.moderation_actions (
  id uuid primary key default pg_catalog.gen_random_uuid(),
  moderator_id uuid references auth.users (id) on delete set null,
  moderation_report_id uuid references public.moderation_reports (id) on delete set null,
  community_submission_id uuid references public.community_submissions (id) on delete set null,
  action text not null check (action in ('reviewed', 'resolved', 'dismissed', 'account_suspended', 'content_hidden', 'correction_requested')),
  details jsonb not null default '{}'::jsonb check (pg_column_size(details) <= 4096),
  created_at timestamptz not null default now()
);

create table if not exists public.notifications (
  id uuid primary key default pg_catalog.gen_random_uuid(),
  user_id uuid not null references auth.users (id) on delete cascade,
  kind text not null check (char_length(kind) <= 80),
  title text not null check (char_length(title) <= 240),
  body text not null default '' check (char_length(body) <= 1200),
  read_at timestamptz,
  created_at timestamptz not null default now()
);

create table if not exists public.audit_logs (
  id uuid primary key default pg_catalog.gen_random_uuid(),
  actor_id uuid references auth.users (id) on delete set null,
  action text not null check (char_length(action) <= 120),
  target_type text not null check (char_length(target_type) <= 80),
  target_id uuid,
  details jsonb not null default '{}'::jsonb check (pg_column_size(details) <= 4096),
  created_at timestamptz not null default now()
);

create index if not exists investigations_owner_updated_idx on public.investigations (owner_id, updated_at desc);
create index if not exists investigations_visibility_updated_idx on public.investigations (visibility, updated_at desc);
create index if not exists claims_investigation_position_idx on public.investigation_claims (investigation_id, position);
create index if not exists evidence_investigation_created_idx on public.evidence_items (investigation_id, created_at desc);
create index if not exists sources_investigation_created_idx on public.evidence_sources (investigation_id, created_at desc);
create index if not exists report_owner_created_idx on public.investigation_reports (owner_id, created_at desc);
create index if not exists community_status_created_idx on public.community_submissions (status, created_at);
create index if not exists moderation_status_created_idx on public.moderation_reports (status, created_at);
create index if not exists notifications_user_created_idx on public.notifications (user_id, created_at desc);
create index if not exists audit_logs_created_idx on public.audit_logs (created_at desc);

create or replace function public.touch_updated_at()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  new.updated_at := now();
  return new;
end;
$$;

create or replace function public.user_has_role(p_user_id uuid, p_role text)
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select exists (
    select 1 from public.user_roles r
    where r.user_id = p_user_id and r.role = p_role
  );
$$;

create or replace function public.is_investigation_owner(p_investigation_id uuid)
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select exists (
    select 1 from public.investigations i
    where i.id = p_investigation_id and i.owner_id = auth.uid()
  );
$$;

create or replace function public.is_report_owner(p_report_id uuid)
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select exists (
    select 1 from public.investigation_reports r
    where r.id = p_report_id and r.owner_id = auth.uid()
  );
$$;

create or replace function public.is_shareable_token(p_share_token uuid)
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select exists (
    select 1 from public.investigation_reports r
    where r.share_token = p_share_token
      and r.is_current
      and r.visibility in ('public', 'unlisted')
  );
$$;

create or replace function public.is_report_share_token_pair(p_report_id uuid, p_share_token uuid)
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select exists (
    select 1 from public.investigation_reports r
    where r.id = p_report_id
      and r.share_token = p_share_token
      and r.is_current
      and r.visibility in ('public', 'unlisted')
  );
$$;

create or replace function public.current_user_is_staff()
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select public.user_has_role(auth.uid(), 'moderator') or public.user_has_role(auth.uid(), 'admin');
$$;

create or replace function public.current_user_is_admin()
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select public.user_has_role(auth.uid(), 'admin');
$$;

create or replace function public.save_investigation(
  p_investigation_id uuid,
  p_title text,
  p_submission_type text,
  p_submission_text text,
  p_source_url text,
  p_source_metadata jsonb,
  p_claims jsonb,
  p_evidence jsonb,
  p_report_content jsonb,
  p_visibility text,
  p_correction_note text default ''
)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_owner uuid := auth.uid();
  v_investigation_id uuid;
  v_share_token uuid;
  v_version integer;
  v_claim_ids uuid[] := array[]::uuid[];
  v_claim jsonb;
  v_evidence jsonb;
  v_position integer := 0;
  v_claim_index integer;
  v_claim_id uuid;
  v_source_id uuid;
  v_report_claim jsonb;
  v_citation jsonb;
  v_report_position integer := 0;
  v_attached_count integer;
  v_claim_text text;
  v_claim_assessment text;
  v_relation text;
  v_source_title text;
  v_source_url text;
  v_report_id uuid;
  v_evidence_count integer := 0;
begin
  if v_owner is null then raise exception 'Authentication required.' using errcode = '42501'; end if;
  if p_title is null or char_length(trim(p_title)) < 3 or char_length(trim(p_title)) > 140 then
    raise exception 'Invalid investigation title.' using errcode = '22023';
  end if;
  if p_submission_type not in ('text', 'url', 'image', 'document', 'video') then
    raise exception 'Unsupported submission type.' using errcode = '22023';
  end if;
  if p_visibility not in ('private', 'unlisted', 'public') then
    raise exception 'Unsupported visibility.' using errcode = '22023';
  end if;
  if p_submission_text is not null and char_length(p_submission_text) > 20000 then
    raise exception 'Submission text is too long.' using errcode = '22023';
  end if;
  if p_correction_note is not null and char_length(p_correction_note) > 1000 then
    raise exception 'Correction note exceeds the allowed limit.' using errcode = '22023';
  end if;
  if p_source_url is not null and not public.is_safe_public_https_url(p_source_url) then
    raise exception 'Only HTTPS source URLs are accepted.' using errcode = '22023';
  end if;
  if p_claims is null or jsonb_typeof(p_claims) <> 'array' then
    raise exception 'Claims must be a JSON array.' using errcode = '22023';
  end if;
  if jsonb_array_length(p_claims) < 1 or jsonb_array_length(p_claims) > 12 then
    raise exception 'Provide between one and twelve claims.' using errcode = '22023';
  end if;
  if p_evidence is null or jsonb_typeof(p_evidence) <> 'array' then
    raise exception 'Evidence must be a JSON array.' using errcode = '22023';
  end if;
  if jsonb_array_length(p_evidence) > 40 then
    raise exception 'Evidence list exceeds the allowed limit.' using errcode = '22023';
  end if;
  if p_report_content is null or jsonb_typeof(p_report_content) <> 'object'
     or pg_column_size(p_report_content) > 100000
     or p_report_content ->> 'schemaVersion' is distinct from '1'
     or p_report_content ->> 'title' is distinct from trim(p_title)
     or p_report_content ->> 'submissionType' is distinct from p_submission_type
     or p_report_content ->> 'authorLabel' is distinct from 'TRACE investigator'
     or not (p_report_content ?& array['schemaVersion', 'title', 'summary', 'overallAssessment', 'overallExplanation', 'submissionType', 'sourceUrl', 'claims', 'limitations', 'methodology', 'provenance', 'timeline', 'createdAt', 'updatedAt', 'authorLabel'])
     or exists (
       select 1 from jsonb_object_keys(p_report_content) as report_key(key)
       where report_key.key not in ('schemaVersion', 'title', 'summary', 'overallAssessment', 'overallExplanation', 'submissionType', 'sourceUrl', 'claims', 'limitations', 'methodology', 'provenance', 'timeline', 'createdAt', 'updatedAt', 'authorLabel')
     ) then
    raise exception 'Invalid, oversized or unsafe report snapshot.' using errcode = '22023';
  end if;
  if coalesce(p_report_content ->> 'overallAssessment', 'not_assessed') not in ('supported', 'contradicted', 'partial', 'misleading', 'unverified', 'insufficient', 'not_assessed') then
    raise exception 'Invalid overall assessment.' using errcode = '22023';
  end if;
  if jsonb_typeof(p_report_content -> 'summary') is distinct from 'string'
     or char_length(p_report_content ->> 'summary') > 2000
     or jsonb_typeof(p_report_content -> 'overallExplanation') is distinct from 'string'
     or char_length(p_report_content ->> 'overallExplanation') > 1200
     or jsonb_typeof(p_report_content -> 'methodology') is distinct from 'string'
     or char_length(p_report_content ->> 'methodology') > 2000
     or jsonb_typeof(p_report_content -> 'createdAt') is distinct from 'string'
     or char_length(p_report_content ->> 'createdAt') not between 1 and 80
     or jsonb_typeof(p_report_content -> 'updatedAt') is distinct from 'string'
     or char_length(p_report_content ->> 'updatedAt') not between 1 and 80 then
    raise exception 'Invalid report text or timeline metadata.' using errcode = '22023';
  end if;
  if jsonb_typeof(p_report_content -> 'limitations') is distinct from 'array'
     or jsonb_array_length(p_report_content -> 'limitations') > 14
     or exists (
       select 1 from jsonb_array_elements(p_report_content -> 'limitations') as limitation(value)
       where jsonb_typeof(limitation.value) is distinct from 'string'
          or char_length(limitation.value #>> '{}') > 1500
     ) then
    raise exception 'Invalid report limitations.' using errcode = '22023';
  end if;
  if jsonb_typeof(p_report_content -> 'provenance') is distinct from 'object'
     or p_report_content -> 'provenance' ->> 'status' is distinct from 'not_inspected'
     or jsonb_typeof(p_report_content -> 'provenance' -> 'explanation') is distinct from 'string'
     or char_length(p_report_content -> 'provenance' ->> 'explanation') not between 1 and 1000
     or exists (
       select 1 from jsonb_object_keys(p_report_content -> 'provenance') as provenance_key(key)
       where provenance_key.key not in ('status', 'explanation')
     ) then
    raise exception 'Invalid report provenance.' using errcode = '22023';
  end if;
  if jsonb_typeof(p_report_content -> 'timeline') is distinct from 'array'
     or jsonb_array_length(p_report_content -> 'timeline') > 10
     or exists (
       select 1 from jsonb_array_elements(p_report_content -> 'timeline') as event(value)
       where jsonb_typeof(event.value) is distinct from 'object'
          or event.value ->> 'label' is null or char_length(event.value ->> 'label') not between 1 and 120
          or event.value ->> 'timestamp' is null or char_length(event.value ->> 'timestamp') not between 1 and 80
          or event.value ->> 'note' is null or char_length(event.value ->> 'note') > 500
          or exists (
            select 1 from jsonb_object_keys(event.value) as event_key(key)
            where event_key.key not in ('label', 'timestamp', 'note')
          )
     ) then
    raise exception 'Invalid report timeline.' using errcode = '22023';
  end if;
  if p_report_content ->> 'overallAssessment' <> 'not_assessed'
     and char_length(trim(coalesce(p_report_content ->> 'overallExplanation', ''))) = 0 then
    raise exception 'A plain-language explanation is required for an assessment.' using errcode = '22023';
  end if;
  if p_report_content ->> 'overallAssessment' in ('supported', 'contradicted', 'partial', 'misleading')
     and jsonb_array_length(p_evidence) = 0 then
    raise exception 'A factual overall conclusion requires at least one cited source.' using errcode = '22023';
  end if;
  if jsonb_typeof(p_report_content -> 'claims') is distinct from 'array'
     or jsonb_array_length(p_report_content -> 'claims') < 1
     or jsonb_array_length(p_report_content -> 'claims') > 12
     or jsonb_array_length(p_report_content -> 'claims') <> jsonb_array_length(p_claims) then
    raise exception 'Report claims must match the submitted claim list.' using errcode = '22023';
  end if;
  if p_report_content ? 'sourceUrl' and p_report_content -> 'sourceUrl' <> 'null'::jsonb
     and (p_source_url is null or p_report_content ->> 'sourceUrl' <> p_source_url) then
    raise exception 'Report source URL does not match the submitted source.' using errcode = '22023';
  end if;
  if p_source_metadata is not null and pg_column_size(p_source_metadata) > 4096 then
    raise exception 'Source metadata exceeds the allowed limit.' using errcode = '22023';
  end if;

  if p_investigation_id is null then
    insert into public.investigations (owner_id, title, submission_type, submission_text, source_url, source_metadata, status, visibility)
    values (v_owner, trim(p_title), p_submission_type, p_submission_text, p_source_url, coalesce(p_source_metadata, '{}'::jsonb), 'report_ready', p_visibility)
    returning id into v_investigation_id;
  else
    update public.investigations
      set title = trim(p_title),
          submission_type = p_submission_type,
          submission_text = p_submission_text,
          source_url = p_source_url,
          source_metadata = coalesce(p_source_metadata, '{}'::jsonb),
          status = 'report_ready',
          visibility = p_visibility,
          updated_at = now()
      where id = p_investigation_id and owner_id = v_owner
      returning id into v_investigation_id;
    if v_investigation_id is null then raise exception 'Investigation not found or not owned by this account.' using errcode = '42501'; end if;
  end if;

  -- The report is a user-authored snapshot, but its claim labels and citations must
  -- agree with the structured rows that the server is about to persist.
  for v_claim in select value from jsonb_array_elements(p_claims) loop
    v_report_position := v_report_position + 1;
    v_report_claim := p_report_content -> 'claims' -> (v_report_position - 1);
    if jsonb_typeof(v_report_claim) is distinct from 'object'
       or not (v_report_claim ?& array['text', 'assessment', 'explanation', 'citations'])
       or exists (select 1 from jsonb_object_keys(v_report_claim) as claim_key(key) where claim_key.key not in ('text', 'assessment', 'explanation', 'citations'))
       or coalesce(v_report_claim ->> 'text', '') <> coalesce(v_claim ->> 'text', '')
       or coalesce(v_report_claim ->> 'assessment', 'not_assessed') <> coalesce(v_claim ->> 'assessment', 'not_assessed') then
      raise exception 'Report claim content does not match its structured claim.' using errcode = '22023';
    end if;
    if coalesce(v_claim ->> 'assessment', 'not_assessed') <> 'not_assessed'
       and char_length(trim(coalesce(v_claim ->> 'explanation', ''))) = 0 then
      raise exception 'A plain-language explanation is required for each assessment.' using errcode = '22023';
    end if;
    if coalesce(v_report_claim ->> 'explanation', '') <> coalesce(v_claim ->> 'explanation', '') then
      raise exception 'Report claim explanation does not match the structured claim.' using errcode = '22023';
    end if;
    v_attached_count := (
      select count(*) from jsonb_array_elements(p_evidence) e
      where nullif(e ->> 'claim_index', '')::integer = v_report_position - 1
    );
    if jsonb_typeof(v_report_claim -> 'citations') is distinct from 'array'
       or jsonb_array_length(v_report_claim -> 'citations') <> v_attached_count then
      raise exception 'Every report citation must correspond to an evidence item attached to that claim.' using errcode = '22023';
    end if;
    if coalesce(v_claim ->> 'assessment', 'not_assessed') in ('supported', 'contradicted', 'partial', 'misleading')
       and v_attached_count = 0 then
      raise exception 'A factual claim conclusion requires at least one citation.' using errcode = '22023';
    end if;
    for v_citation in select value from jsonb_array_elements(v_report_claim -> 'citations') loop
      if jsonb_typeof(v_citation) is distinct from 'object'
         or not (v_citation ?& array['title', 'url', 'publisher', 'publishedAt', 'relationship', 'excerpt', 'origin', 'reviewStatus'])
         or exists (select 1 from jsonb_object_keys(v_citation) as citation_key(key) where citation_key.key not in ('title', 'url', 'publisher', 'publishedAt', 'relationship', 'excerpt', 'origin', 'reviewStatus'))
         or jsonb_typeof(v_citation -> 'title') is distinct from 'string'
         or char_length(v_citation ->> 'title') not between 1 and 400
         or not public.is_safe_public_https_url(v_citation ->> 'url')
         or jsonb_typeof(v_citation -> 'publisher') is distinct from 'string'
         or char_length(v_citation ->> 'publisher') > 200
         or (v_citation -> 'publishedAt' <> 'null'::jsonb and jsonb_typeof(v_citation -> 'publishedAt') is distinct from 'string')
         or (v_citation ->> 'publishedAt' is not null and char_length(v_citation ->> 'publishedAt') > 80)
         or v_citation ->> 'relationship' not in ('supports', 'contradicts', 'context')
         or jsonb_typeof(v_citation -> 'excerpt') is distinct from 'string'
         or char_length(v_citation ->> 'excerpt') > 1500
         or v_citation ->> 'origin' is distinct from 'user_submitted'
         or v_citation ->> 'reviewStatus' is distinct from 'unverified' then
        raise exception 'Invalid or unsafe report citation.' using errcode = '22023';
      end if;
      if not exists (
        select 1 from jsonb_array_elements(p_evidence) e
        where nullif(e ->> 'claim_index', '')::integer = v_report_position - 1
          and e ->> 'url' = v_citation ->> 'url'
          and e ->> 'title' = v_citation ->> 'title'
          and coalesce(nullif(trim(e ->> 'publisher'), ''), 'Publisher not supplied') = v_citation ->> 'publisher'
          and coalesce(e ->> 'published_at', '') = coalesce(v_citation ->> 'publishedAt', '')
          and coalesce(e ->> 'relation', 'context') = v_citation ->> 'relationship'
          and left(coalesce(e ->> 'excerpt', ''), 1500) = v_citation ->> 'excerpt'
      ) then
        raise exception 'A report citation does not match its saved evidence item.' using errcode = '22023';
      end if;
    end loop;
    for v_evidence in
      select value from jsonb_array_elements(p_evidence)
      where nullif(value ->> 'claim_index', '')::integer = v_report_position - 1
    loop
      if not exists (
        select 1 from jsonb_array_elements(v_report_claim -> 'citations') c
        where c ->> 'url' = v_evidence ->> 'url'
          and c ->> 'title' = v_evidence ->> 'title'
          and c ->> 'relationship' = coalesce(v_evidence ->> 'relation', 'context')
          and c ->> 'excerpt' = left(coalesce(v_evidence ->> 'excerpt', ''), 1500)
      ) then
        raise exception 'A saved evidence item is missing from its report snapshot.' using errcode = '22023';
      end if;
    end loop;
  end loop;

  -- Keep the existing share token for an active shared report only when the owner
  -- keeps sharing enabled. Tokens are generated by PostgreSQL, never trusted from the browser.
  select r.share_token into v_share_token
  from public.investigation_reports r
  where r.investigation_id = v_investigation_id and r.is_current
  limit 1;
  update public.investigation_reports
    set is_current = false,
        share_token = null,
        visibility = case when p_visibility = 'private' then 'private' else visibility end
    where investigation_id = v_investigation_id and is_current;

  if p_visibility = 'private' then
    v_share_token := null;
  elsif v_share_token is null then
    v_share_token := pg_catalog.gen_random_uuid();
  end if;

  delete from public.evidence_items where investigation_id = v_investigation_id;
  delete from public.evidence_sources where investigation_id = v_investigation_id;
  delete from public.investigation_claims where investigation_id = v_investigation_id;

  for v_claim in select value from jsonb_array_elements(p_claims) loop
    v_position := v_position + 1;
    v_claim_text := trim(coalesce(v_claim ->> 'text', ''));
    v_claim_assessment := coalesce(v_claim ->> 'assessment', 'not_assessed');
    if char_length(v_claim_text) < 1 or char_length(v_claim_text) > 2000 then
      raise exception 'Claim text length is outside the permitted range.' using errcode = '22023';
    end if;
    if v_claim_assessment not in ('supported', 'contradicted', 'partial', 'misleading', 'unverified', 'insufficient', 'not_assessed') then
      raise exception 'Invalid claim assessment.' using errcode = '22023';
    end if;
    if char_length(coalesce(v_claim ->> 'explanation', '')) > 1200 then
      raise exception 'Claim explanation is too long.' using errcode = '22023';
    end if;
    insert into public.investigation_claims (investigation_id, position, claim_text, assessment, explanation)
    values (v_investigation_id, v_position, v_claim_text, v_claim_assessment, coalesce(v_claim ->> 'explanation', ''))
    returning id into v_claim_id;
    v_claim_ids := array_append(v_claim_ids, v_claim_id);
  end loop;

  for v_evidence in select value from jsonb_array_elements(coalesce(p_evidence, '[]'::jsonb)) loop
    v_evidence_count := v_evidence_count + 1;
    v_claim_index := nullif(v_evidence ->> 'claim_index', '')::integer;
    if v_claim_index is null or v_claim_index < 0 or v_claim_index >= cardinality(v_claim_ids) then
      raise exception 'Evidence must be attached to a claim.' using errcode = '22023';
    end if;
    v_source_title := trim(coalesce(v_evidence ->> 'title', ''));
    v_source_url := trim(coalesce(v_evidence ->> 'url', ''));
    v_relation := coalesce(v_evidence ->> 'relation', 'context');
    if char_length(v_source_title) < 1 or char_length(v_source_title) > 400 then
      raise exception 'Invalid evidence source title.' using errcode = '22023';
    end if;
    if not public.is_safe_public_https_url(v_source_url) then
      raise exception 'Evidence sources must use HTTPS and be no longer than 2,048 characters.' using errcode = '22023';
    end if;
    if v_relation not in ('supports', 'contradicts', 'context') then
      raise exception 'Invalid evidence relationship.' using errcode = '22023';
    end if;
    insert into public.evidence_sources (investigation_id, url, title, publisher, published_at, retrieval_method, review_status)
    values (
      v_investigation_id,
      v_source_url,
      v_source_title,
      left(coalesce(v_evidence ->> 'publisher', ''), 200),
      nullif(v_evidence ->> 'published_at', '')::timestamptz,
      'user_submitted',
      'unverified'
    ) returning id into v_source_id;
    insert into public.evidence_items (investigation_id, claim_id, source_id, relationship, excerpt)
    values (
      v_investigation_id,
      v_claim_ids[v_claim_index + 1],
      v_source_id,
      v_relation,
      left(coalesce(v_evidence ->> 'excerpt', ''), 1500)
    );
  end loop;

  select coalesce(max(r.version), 0) + 1 into v_version
  from public.investigation_reports r where r.investigation_id = v_investigation_id;
  if v_version > 1 and coalesce(p_correction_note, '') ~ '^[[:space:]]*$' then
    raise exception 'A correction or update note is required for every report update.' using errcode = '22023';
  end if;

  insert into public.investigation_reports (
    investigation_id, owner_id, version, visibility, share_token, report_content,
    correction_note, is_current, published_at
  ) values (
    v_investigation_id, v_owner, v_version, p_visibility, v_share_token,
    p_report_content, left(coalesce(p_correction_note, ''), 1000), true,
    case when p_visibility = 'private' then null else now() end
  ) returning id into v_report_id;

  insert into public.investigation_events (investigation_id, actor_id, event_type, details)
  values (
    v_investigation_id,
    v_owner,
    case when v_version = 1 then 'created' else 'report_saved' end,
    jsonb_build_object('version', v_version, 'visibility', p_visibility, 'evidence_items', v_evidence_count)
  );

  insert into public.audit_logs (actor_id, action, target_type, target_id, details)
  values (v_owner, 'investigation_report_saved', 'investigation', v_investigation_id, jsonb_build_object('version', v_version, 'visibility', p_visibility));

  return jsonb_build_object(
    'investigation_id', v_investigation_id,
    'report_id', v_report_id,
    'share_token', v_share_token,
    'version', v_version
  );
end;
$$;

create or replace function public.get_shared_report(p_share_token uuid)
returns jsonb
language plpgsql
stable
security definer
set search_path = ''
as $$
declare
  v_report public.investigation_reports%rowtype;
  v_history jsonb;
begin
  select r.* into v_report
  from public.investigation_reports r
  where r.share_token = p_share_token
    and r.is_current
    and r.visibility in ('public', 'unlisted')
  limit 1;
  if not found then return null; end if;

  select coalesce(jsonb_agg(history_row.value order by history_row.version desc), '[]'::jsonb)
  into v_history
  from (
    select prior.version,
      jsonb_build_object(
        'version', prior.version,
        'published_at', prior.published_at,
        'change_note', left(prior.correction_note, 1000)
      ) as value
    from public.investigation_reports prior
    where prior.investigation_id = v_report.investigation_id
      and prior.id <> v_report.id
      and prior.published_at is not null
      and prior.visibility in ('public', 'unlisted')
    order by prior.version desc
    limit 50
  ) history_row;

  return jsonb_build_object(
    'report_id', v_report.id,
    'investigation_id', v_report.investigation_id,
    'version', v_report.version,
    'visibility', v_report.visibility,
    'share_token', v_report.share_token,
    'published_at', coalesce(v_report.published_at, v_report.created_at),
    'correction_note', v_report.correction_note,
    'content', v_report.report_content,
    'history', v_history
  );
end;
$$;

create or replace function public.list_public_reports(p_limit integer default 40)
returns table (
  report_id uuid,
  share_token uuid,
  title text,
  summary text,
  overall_assessment text,
  created_at timestamptz,
  claim_count integer
)
language sql
stable
security definer
set search_path = ''
as $$
  select
    r.id,
    r.share_token,
    left(coalesce(r.report_content ->> 'title', 'Untitled investigation'), 240),
    left(coalesce(r.report_content ->> 'summary', ''), 500),
    case when coalesce(r.report_content ->> 'overallAssessment', 'not_assessed') in ('supported', 'contradicted', 'partial', 'misleading', 'unverified', 'insufficient', 'not_assessed')
      then r.report_content ->> 'overallAssessment' else 'not_assessed' end,
    coalesce(r.published_at, r.created_at),
    case when jsonb_typeof(r.report_content -> 'claims') = 'array'
      then jsonb_array_length(r.report_content -> 'claims') else 0 end
  from public.investigation_reports r
  where r.is_current and r.visibility = 'public' and r.share_token is not null
  order by coalesce(r.published_at, r.created_at) desc
  limit greatest(1, least(coalesce(p_limit, 40), 100));
$$;

create or replace function public.get_admin_dashboard_metrics()
returns jsonb
language plpgsql
stable
security definer
set search_path = ''
as $$
begin
  if not public.current_user_is_admin() then raise exception 'Administrator access required.' using errcode = '42501'; end if;
  return jsonb_build_object(
    'registered_users', (select count(*) from auth.users),
    'investigations', (select count(*) from public.investigations),
    'completed_investigations', (select count(*) from public.investigations where status = 'report_ready'),
    'public_reports', (select count(*) from public.investigation_reports where is_current and visibility = 'public'),
    'pending_community_submissions', (select count(*) from public.community_submissions where status in ('pending', 'under_review')),
    'pending_moderation_reports', (select count(*) from public.moderation_reports where status in ('pending', 'under_review')),
    'generated_at', now()
  );
end;
$$;

create or replace function public.get_moderation_queue(p_limit integer default 50)
returns table (
  moderation_report_id uuid,
  share_token uuid,
  reason text,
  status text,
  created_at timestamptz,
  report_title text
)
language plpgsql
stable
security definer
set search_path = ''
as $$
begin
  if not public.current_user_is_staff() then raise exception 'Moderator access required.' using errcode = '42501'; end if;
  return query
  select m.id, m.share_token, m.reason, m.status, m.created_at,
    left(coalesce(r.report_content ->> 'title', 'Unavailable report'), 240)
  from public.moderation_reports m
  left join public.investigation_reports r on r.id = m.report_id
  where m.status in ('pending', 'under_review')
  order by m.created_at asc
  limit greatest(1, least(coalesce(p_limit, 50), 100));
end;
$$;

create or replace function public.get_community_submission_queue(p_limit integer default 50)
returns table (
  community_submission_id uuid,
  share_token uuid,
  kind text,
  title text,
  content text,
  source_url text,
  status text,
  created_at timestamptz,
  report_title text
)
language plpgsql
stable
security definer
set search_path = ''
as $$
begin
  if not public.current_user_is_staff() then raise exception 'Moderator access required.' using errcode = '42501'; end if;
  return query
  select c.id, c.share_token, c.kind, c.title, c.content, c.source_url, c.status, c.created_at,
    left(coalesce(r.report_content ->> 'title', 'Unavailable report'), 240)
  from public.community_submissions c
  left join public.investigation_reports r on r.share_token = c.share_token and r.is_current
  where c.status in ('pending', 'under_review')
  order by c.created_at asc
  limit greatest(1, least(coalesce(p_limit, 50), 100));
end;
$$;

create or replace function public.resolve_moderation_report(
  p_moderation_report_id uuid,
  p_status text,
  p_resolution_note text
)
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_actor uuid := auth.uid();
begin
  if not public.current_user_is_staff() then raise exception 'Moderator access required.' using errcode = '42501'; end if;
  if p_status not in ('under_review', 'resolved', 'dismissed') then raise exception 'Invalid moderation status.' using errcode = '22023'; end if;
  update public.moderation_reports
    set status = p_status,
        resolution_note = left(coalesce(p_resolution_note, ''), 1000),
        reviewed_by = v_actor,
        reviewed_at = now()
  where id = p_moderation_report_id;
  if not found then return false; end if;
  insert into public.moderation_actions (moderator_id, moderation_report_id, action, details)
  values (v_actor, p_moderation_report_id, case when p_status = 'under_review' then 'reviewed' else p_status end, jsonb_build_object('resolution_note', left(coalesce(p_resolution_note, ''), 1000)));
  insert into public.audit_logs (actor_id, action, target_type, target_id, details)
  values (v_actor, 'moderation_report_' || p_status, 'moderation_report', p_moderation_report_id, '{}'::jsonb);
  return true;
end;
$$;

create or replace function public.resolve_community_submission(
  p_community_submission_id uuid,
  p_status text,
  p_resolution_note text
)
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_actor uuid := auth.uid();
  v_action text;
begin
  if not public.current_user_is_staff() then raise exception 'Moderator access required.' using errcode = '42501'; end if;
  if p_status not in ('under_review', 'accepted', 'rejected') then raise exception 'Invalid community-review status.' using errcode = '22023'; end if;
  update public.community_submissions
    set status = p_status,
        reviewed_by = v_actor,
        reviewed_at = now()
  where id = p_community_submission_id;
  if not found then return false; end if;
  v_action := case when p_status = 'under_review' then 'reviewed' when p_status = 'accepted' then 'resolved' else 'dismissed' end;
  insert into public.moderation_actions (moderator_id, community_submission_id, action, details)
  values (v_actor, p_community_submission_id, v_action, jsonb_build_object(
    'status', p_status,
    'resolution_note', left(coalesce(p_resolution_note, ''), 1000)
  ));
  insert into public.audit_logs (actor_id, action, target_type, target_id, details)
  values (v_actor, 'community_submission_' || p_status, 'community_submission', p_community_submission_id, '{}'::jsonb);
  return true;
end;
$$;

create or replace function public.delete_my_account()
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_user_id uuid := auth.uid();
begin
  if v_user_id is null then raise exception 'Authentication required.' using errcode = '42501'; end if;
  delete from auth.users where id = v_user_id;
  return found;
end;
$$;

create or replace function public.delete_investigation(p_investigation_id uuid)
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_user_id uuid := auth.uid();
begin
  if v_user_id is null then raise exception 'Authentication required.' using errcode = '42501'; end if;
  delete from public.investigations where id = p_investigation_id and owner_id = v_user_id;
  if not found then return false; end if;
  insert into public.audit_logs (actor_id, action, target_type, target_id, details)
  values (v_user_id, 'investigation_deleted', 'investigation', p_investigation_id, '{}'::jsonb);
  return true;
end;
$$;

create or replace function public.create_trace_profile_after_signup()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  insert into public.profiles (id, display_name)
  values (new.id, left(coalesce(new.raw_user_meta_data ->> 'display_name', ''), 80))
  on conflict (id) do nothing;
  return new;
end;
$$;

drop trigger if exists trace_auth_user_profile on auth.users;
create trigger trace_auth_user_profile
after insert on auth.users
for each row execute function public.create_trace_profile_after_signup();

drop trigger if exists trace_profiles_updated_at on public.profiles;
create trigger trace_profiles_updated_at before update on public.profiles
for each row execute function public.touch_updated_at();
drop trigger if exists trace_investigations_updated_at on public.investigations;
create trigger trace_investigations_updated_at before update on public.investigations
for each row execute function public.touch_updated_at();
drop trigger if exists trace_claims_updated_at on public.investigation_claims;
create trigger trace_claims_updated_at before update on public.investigation_claims
for each row execute function public.touch_updated_at();

-- RLS is enabled on every product table. Anonymous users receive no table access;
-- only the narrowly-scoped report RPCs expose public/unlisted snapshots.
alter table public.profiles enable row level security;
alter table public.user_roles enable row level security;
alter table public.investigations enable row level security;
alter table public.investigation_claims enable row level security;
alter table public.evidence_sources enable row level security;
alter table public.evidence_items enable row level security;
alter table public.provenance_results enable row level security;
alter table public.investigation_events enable row level security;
alter table public.investigation_reports enable row level security;
alter table public.report_permissions enable row level security;
alter table public.saved_investigations enable row level security;
alter table public.saved_reports enable row level security;
alter table public.community_submissions enable row level security;
alter table public.moderation_reports enable row level security;
alter table public.moderation_actions enable row level security;
alter table public.notifications enable row level security;
alter table public.audit_logs enable row level security;

-- Recreate named policies so a reviewed migration can be applied to a clean TRACE project.
drop policy if exists trace_profiles_read_own on public.profiles;
create policy trace_profiles_read_own on public.profiles for select to authenticated using (id = auth.uid());
drop policy if exists trace_profiles_update_own on public.profiles;
create policy trace_profiles_update_own on public.profiles for update to authenticated using (id = auth.uid()) with check (id = auth.uid());

-- No direct select/write policy on user_roles: clients cannot grant themselves roles.
drop policy if exists trace_investigations_read_own on public.investigations;
create policy trace_investigations_read_own on public.investigations for select to authenticated using (owner_id = auth.uid());
drop policy if exists trace_claims_read_owner on public.investigation_claims;
create policy trace_claims_read_owner on public.investigation_claims for select to authenticated using (public.is_investigation_owner(investigation_id));
drop policy if exists trace_sources_read_owner on public.evidence_sources;
create policy trace_sources_read_owner on public.evidence_sources for select to authenticated using (public.is_investigation_owner(investigation_id));
drop policy if exists trace_evidence_read_owner on public.evidence_items;
create policy trace_evidence_read_owner on public.evidence_items for select to authenticated using (public.is_investigation_owner(investigation_id));
drop policy if exists trace_provenance_read_owner on public.provenance_results;
create policy trace_provenance_read_owner on public.provenance_results for select to authenticated using (public.is_investigation_owner(investigation_id));
drop policy if exists trace_events_read_owner on public.investigation_events;
create policy trace_events_read_owner on public.investigation_events for select to authenticated using (public.is_investigation_owner(investigation_id));
drop policy if exists trace_reports_read_owner on public.investigation_reports;
create policy trace_reports_read_owner on public.investigation_reports for select to authenticated using (owner_id = auth.uid());
drop policy if exists trace_report_permissions_owner_read on public.report_permissions;
create policy trace_report_permissions_owner_read on public.report_permissions for select to authenticated using (public.is_report_owner(report_id));
drop policy if exists trace_report_permissions_owner_manage on public.report_permissions;
create policy trace_report_permissions_owner_manage on public.report_permissions for all to authenticated using (public.is_report_owner(report_id)) with check (public.is_report_owner(report_id) and granted_by = auth.uid());

-- User workspace data can be accessed only by its authenticated owner.
drop policy if exists trace_saved_investigations_owner on public.saved_investigations;
create policy trace_saved_investigations_owner on public.saved_investigations for all to authenticated using (user_id = auth.uid() and public.is_investigation_owner(investigation_id)) with check (user_id = auth.uid() and public.is_investigation_owner(investigation_id));
drop policy if exists trace_saved_reports_owner_read on public.saved_reports;
create policy trace_saved_reports_owner_read on public.saved_reports for select to authenticated using (user_id = auth.uid());
drop policy if exists trace_saved_reports_owner_insert on public.saved_reports;
create policy trace_saved_reports_owner_insert on public.saved_reports for insert to authenticated with check (user_id = auth.uid() and public.is_shareable_token(share_token));
drop policy if exists trace_saved_reports_owner_update on public.saved_reports;
create policy trace_saved_reports_owner_update on public.saved_reports for update to authenticated using (user_id = auth.uid()) with check (user_id = auth.uid() and public.is_shareable_token(share_token));
drop policy if exists trace_saved_reports_owner_delete on public.saved_reports;
create policy trace_saved_reports_owner_delete on public.saved_reports for delete to authenticated using (user_id = auth.uid());

-- Contributions are pending and private to the contributor and staff until a moderator reviews them.
drop policy if exists trace_community_insert_own on public.community_submissions;
create policy trace_community_insert_own on public.community_submissions for insert to authenticated with check (submitted_by = auth.uid() and status = 'pending' and public.is_shareable_token(share_token));
drop policy if exists trace_community_read_own_or_staff on public.community_submissions;
create policy trace_community_read_own_or_staff on public.community_submissions for select to authenticated using (submitted_by = auth.uid() or public.current_user_is_staff());
drop policy if exists trace_moderation_insert_own on public.moderation_reports;
create policy trace_moderation_insert_own on public.moderation_reports for insert to authenticated with check (reported_by = auth.uid() and status = 'pending' and public.is_report_share_token_pair(report_id, share_token));
drop policy if exists trace_moderation_read_own_or_staff on public.moderation_reports;
create policy trace_moderation_read_own_or_staff on public.moderation_reports for select to authenticated using (reported_by = auth.uid() or public.current_user_is_staff());
drop policy if exists trace_moderation_actions_staff_read on public.moderation_actions;
create policy trace_moderation_actions_staff_read on public.moderation_actions for select to authenticated using (public.current_user_is_staff());
drop policy if exists trace_notifications_read_own on public.notifications;
create policy trace_notifications_read_own on public.notifications for select to authenticated using (user_id = auth.uid());
drop policy if exists trace_notifications_update_own on public.notifications;
create policy trace_notifications_update_own on public.notifications for update to authenticated using (user_id = auth.uid()) with check (user_id = auth.uid());
drop policy if exists trace_audit_logs_admin_read on public.audit_logs;
create policy trace_audit_logs_admin_read on public.audit_logs for select to authenticated using (public.current_user_is_admin());

-- Remove any project default table grants, then add back only the access below.
revoke all on public.profiles, public.user_roles, public.investigations,
  public.investigation_claims, public.evidence_sources, public.evidence_items,
  public.provenance_results, public.investigation_events, public.investigation_reports,
  public.report_permissions, public.saved_investigations, public.saved_reports,
  public.community_submissions, public.moderation_reports, public.moderation_actions,
  public.notifications, public.audit_logs from public, anon, authenticated;

grant select on public.profiles, public.investigations, public.investigation_claims,
  public.evidence_sources, public.evidence_items, public.provenance_results,
  public.investigation_events, public.investigation_reports, public.report_permissions,
  public.saved_investigations, public.saved_reports, public.community_submissions,
  public.moderation_reports, public.moderation_actions, public.notifications,
  public.audit_logs to authenticated;
grant update (display_name, locale) on public.profiles to authenticated;
grant insert, update, delete on public.report_permissions to authenticated;
grant select, insert, update, delete on public.saved_investigations, public.saved_reports to authenticated;
grant insert, select on public.community_submissions, public.moderation_reports to authenticated;
grant update (read_at) on public.notifications to authenticated;

-- Public API surface: exact-token read for shared reports and a public-only index.
revoke all on function public.get_shared_report(uuid) from public;
revoke all on function public.list_public_reports(integer) from public;
revoke all on function public.save_investigation(uuid, text, text, text, text, jsonb, jsonb, jsonb, jsonb, text, text) from public;
revoke all on function public.get_admin_dashboard_metrics() from public;
revoke all on function public.get_moderation_queue(integer) from public;
revoke all on function public.get_community_submission_queue(integer) from public;
revoke all on function public.resolve_moderation_report(uuid, text, text) from public;
revoke all on function public.resolve_community_submission(uuid, text, text) from public;
revoke all on function public.delete_my_account() from public;
revoke all on function public.delete_investigation(uuid) from public;
revoke all on function public.current_user_is_staff() from public;
revoke all on function public.current_user_is_admin() from public;
revoke all on function public.is_investigation_owner(uuid) from public;
revoke all on function public.is_report_owner(uuid) from public;
revoke all on function public.is_report_share_token_pair(uuid, uuid) from public;
revoke all on function public.is_shareable_token(uuid) from public;
revoke all on function public.user_has_role(uuid, text) from public;
revoke all on function public.is_safe_public_https_url(text) from public;
revoke all on function public.touch_updated_at() from public;
revoke all on function public.create_trace_profile_after_signup() from public;

-- Supabase installs explicit default EXECUTE grants on functions for API roles. Removing
-- the PUBLIC grant above alone does not remove its direct anon grants, so close those
-- explicitly before exposing the small intended RPC surface below.
revoke all on function public.is_safe_public_https_url(text) from anon, public;
revoke all on function public.touch_updated_at() from anon, authenticated, public;
revoke all on function public.user_has_role(uuid, text) from anon, public;
revoke all on function public.is_investigation_owner(uuid) from anon, public;
revoke all on function public.is_report_owner(uuid) from anon, public;
revoke all on function public.is_shareable_token(uuid) from anon, public;
revoke all on function public.is_report_share_token_pair(uuid, uuid) from anon, public;
revoke all on function public.current_user_is_staff() from anon, public;
revoke all on function public.current_user_is_admin() from anon, public;
revoke all on function public.save_investigation(uuid, text, text, text, text, jsonb, jsonb, jsonb, jsonb, text, text) from anon, public;
revoke all on function public.get_shared_report(uuid) from anon, public;
revoke all on function public.list_public_reports(integer) from anon, public;
revoke all on function public.get_admin_dashboard_metrics() from anon, public;
revoke all on function public.get_moderation_queue(integer) from anon, public;
revoke all on function public.get_community_submission_queue(integer) from anon, public;
revoke all on function public.resolve_moderation_report(uuid, text, text) from anon, public;
revoke all on function public.resolve_community_submission(uuid, text, text) from anon, public;
revoke all on function public.delete_my_account() from anon, public;
revoke all on function public.delete_investigation(uuid) from anon, public;
revoke all on function public.create_trace_profile_after_signup() from anon, authenticated, public;

grant execute on function public.is_safe_public_https_url(text) to authenticated;
grant execute on function public.get_shared_report(uuid) to anon, authenticated;
grant execute on function public.list_public_reports(integer) to anon, authenticated;
grant execute on function public.save_investigation(uuid, text, text, text, text, jsonb, jsonb, jsonb, jsonb, text, text) to authenticated;
grant execute on function public.get_admin_dashboard_metrics() to authenticated;
grant execute on function public.get_moderation_queue(integer) to authenticated;
grant execute on function public.get_community_submission_queue(integer) to authenticated;
grant execute on function public.resolve_moderation_report(uuid, text, text) to authenticated;
grant execute on function public.resolve_community_submission(uuid, text, text) to authenticated;
grant execute on function public.delete_my_account() to authenticated;
grant execute on function public.delete_investigation(uuid) to authenticated;
grant execute on function public.current_user_is_staff() to authenticated;
grant execute on function public.current_user_is_admin() to authenticated;
grant execute on function public.is_investigation_owner(uuid) to authenticated;
grant execute on function public.is_report_owner(uuid) to authenticated;
grant execute on function public.is_report_share_token_pair(uuid, uuid) to authenticated;
grant execute on function public.is_shareable_token(uuid) to authenticated;

-- Staff roles are intentionally assigned manually in the SQL editor after account verification:
-- INSERT INTO public.user_roles (user_id, role, assigned_by)
-- VALUES ('<verified-auth-user-uuid>', 'admin', '<verified-auth-user-uuid>');
-- Never expose this table or a role-assignment function to browser clients.
