"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { ArrowRight, Check, Cloud, FileSearch, LoaderCircle, LockKeyhole, ShieldCheck, Trash2, UserRound } from "lucide-react";
import { useAuth } from "@/components/trace/AuthProvider";
import { readLocalInvestigations, deleteLocalInvestigation } from "@/lib/trace/local-store";
import type { InvestigationDraft } from "@/lib/trace/types";

interface InvestigationRow {
  id: string;
  title: string;
  status: string;
  visibility: string;
  created_at: string;
  updated_at: string;
}
interface SavedReportRow { id: string; title: string; share_token: string; created_at: string }

const tabs = [
  ["dashboard", "/dashboard", "Overview"],
  ["history", "/history", "History"],
  ["saved", "/saved", "Saved reports"],
  ["profile", "/profile", "Profile"],
  ["settings", "/settings", "Settings"],
] as const;

function formatted(value: string): string {
  try { return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeZone: Intl.DateTimeFormat().resolvedOptions().timeZone }).format(new Date(value)); }
  catch { return "Date unavailable"; }
}

export function WorkspacePanel({ view }: { view: "dashboard" | "history" | "saved" | "profile" | "settings" }) {
  const { supabase, configured, user, loading } = useAuth();
  const [investigations, setInvestigations] = useState<InvestigationRow[]>([]);
  const [savedReports, setSavedReports] = useState<SavedReportRow[]>([]);
  const [localDrafts, setLocalDrafts] = useState<InvestigationDraft[]>([]);
  const [displayName, setDisplayName] = useState("");
  const [locale, setLocale] = useState("en");
  const [profileReady, setProfileReady] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => { setLocalDrafts(readLocalInvestigations()); }, []);

  useEffect(() => {
    if (!user || !supabase) { setLoaded(true); return; }
    let alive = true;
    setLoaded(false);
    Promise.all([
      supabase.from("investigations").select("id,title,status,visibility,created_at,updated_at").order("updated_at", { ascending: false }).limit(50),
      supabase.from("saved_reports").select("id,title,share_token,created_at").order("created_at", { ascending: false }).limit(50),
      supabase.from("profiles").select("display_name,locale").eq("id", user.id).maybeSingle(),
    ]).then(async ([investigationResult, savedResult, profileResult]) => {
      if (!alive) return;
      if (investigationResult.error) setError("Your investigation history could not be loaded. Check the TRACE migration and Row Level Security policies.");
      else setInvestigations((investigationResult.data ?? []) as InvestigationRow[]);
      if (savedResult.error) setError((current) => current || "Saved report records could not be loaded.");
      else setSavedReports((savedResult.data ?? []) as SavedReportRow[]);
      let profile = !profileResult.error ? profileResult.data : null;
      if (!profileResult.error && !profile && supabase) {
        const { data: ensuredProfile, error: ensureError } = await supabase.rpc("ensure_my_trace_profile");
        if (!ensureError && ensuredProfile && typeof ensuredProfile === "object" && !Array.isArray(ensuredProfile)) {
          const ensured = ensuredProfile as Record<string, unknown>;
          profile = {
            display_name: typeof ensured.display_name === "string" ? ensured.display_name : "",
            locale: typeof ensured.locale === "string" ? ensured.locale : "en",
          };
        } else if (ensureError) {
          setError((current) => current || "Profile settings could not be initialized. The TRACE shared-Auth safety migration may not be applied.");
        }
      }
      if (profile) {
        setDisplayName(profile.display_name ?? "");
        setLocale(profile.locale ?? "en");
        setProfileReady(true);
      }
      setLoaded(true);
    }).catch(() => { if (alive) { setError("Workspace data could not be loaded."); setLoaded(true); } });
    return () => { alive = false; };
  }, [user, supabase]);

  const title: Record<typeof view, string> = {
    dashboard: "Your workspace",
    history: "Investigation history",
    saved: "Saved reports",
    profile: "Your profile",
    settings: "Account settings",
  };

  async function saveProfile(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault(); setError(""); setNotice("");
    if (!supabase || !user) return;
    setBusy(true);
    const { error: updateError } = await supabase.from("profiles").update({ display_name: displayName.trim(), locale: locale.trim() || "en" }).eq("id", user.id);
    setBusy(false);
    if (updateError) setError("Profile changes could not be saved.");
    else setNotice("Profile updated.");
  }

  function removeLocal(id: string) {
    if (!window.confirm("Remove this local draft from this browser? Cloud copies are not affected.")) return;
    deleteLocalInvestigation(id);
    setLocalDrafts(readLocalInvestigations());
  }

  const activeInvestigationCount = useMemo(() => investigations.length, [investigations]);

  return (
    <div className="workspace-page">
      <p className="page-kicker">Personal workspace</p>
      <h1>{title[view]}</h1>
      <p className="workspace-page-lede">Private investigations, saved reports and account controls. Server records are protected by owner-scoped Row Level Security.</p>
      <nav className="workspace-tabs" aria-label="Workspace navigation">{tabs.map(([key, href, label]) => <Link className={view === key ? "active" : ""} href={href} key={key}>{label}</Link>)}</nav>
      {error && <div className="alert-box error" role="alert">{error}</div>}{notice && <div className="alert-box success" role="status">{notice}</div>}

      {!configured && <div className="setup-notice"><strong>Cloud workspace is not configured.</strong>Browser drafts remain available locally. A dedicated TRACE Supabase project is required for account, cross-device history and shareable-report features; shared product databases are not used.</div>}
      {configured && !user && <div className="setup-notice"><strong>Sign in to see private workspace records.</strong><Link href="/login">Sign in</Link> or <Link href="/signup">create an account</Link>. Local browser drafts are listed below and remain on this device.</div>}
      {(loading || (user && configured && !loaded)) && <div className="empty-state"><div><LoaderCircle className="spin" size={20} /><p>Loading workspace records…</p></div></div>}

      {view === "dashboard" && <>
        <div className="stat-grid"><div className="stat-card"><span>Cloud investigations</span><strong>{configured && user && loaded ? activeInvestigationCount : "—"}</strong></div><div className="stat-card"><span>Saved reports</span><strong>{configured && user && loaded ? savedReports.length : "—"}</strong></div><div className="stat-card"><span>Local drafts on this device</span><strong>{localDrafts.length}</strong></div></div>
        <div className="data-panel"><div className="data-panel-head"><h2>Recent investigations</h2><Link href="/history">View history <ArrowRight size={12} /></Link></div>{configured && user && loaded && investigations.length ? investigations.slice(0, 6).map((item) => <div className="data-row" key={item.id}><div className="data-row-main"><strong>{item.title}</strong><small>{item.status.replaceAll("_", " ")} · {item.visibility}</small></div><span className="data-row-meta">Updated {formatted(item.updated_at)}</span><span className="data-row-meta">Private account record</span><Link href={`/investigate?draft=${encodeURIComponent(item.id)}`}>Open</Link></div>) : <div className="empty-state"><div><span className="empty-state-icon"><FileSearch size={17} /></span><h3>No cloud investigations yet</h3><p>Save a completed report to your TRACE workspace to build your private history. No user activity is fabricated.</p><Link className="button button-outline button-small" href="/investigate">Start an investigation <ArrowRight size={12} /></Link></div></div>}</div>
        <div className="data-panel"><div className="data-panel-head"><h2>Local drafts</h2><span className="form-hint">This browser only</span></div>{localDrafts.length ? localDrafts.slice(0, 5).map((draft) => <div className="data-row" key={draft.id}><div className="data-row-main"><strong>{draft.title || "Untitled investigation"}</strong><small>{draft.submissionType} · local-only · {draft.claims.length} claim{draft.claims.length === 1 ? "" : "s"}</small></div><span className="data-row-meta">Updated {formatted(draft.updatedAt)}</span><span className="data-row-meta">Not synced</span><Link href={`/investigate?draft=${encodeURIComponent(draft.id)}`}>Continue</Link></div>) : <div className="empty-state"><div><h3>No local drafts found</h3><p>A draft appears after you start an investigation and save it in this browser.</p></div></div>}</div>
      </>}

      {view === "history" && <>
        <div className="data-panel"><div className="data-panel-head"><h2>Cloud-saved investigations</h2><span className="form-hint">Owner-only under RLS</span></div>{configured && user && loaded && investigations.length ? investigations.map((item) => <div className="data-row" key={item.id}><div className="data-row-main"><strong>{item.title}</strong><small>{item.status.replaceAll("_", " ")} · {item.visibility} · Created {formatted(item.created_at)}</small></div><span className="data-row-meta">Updated {formatted(item.updated_at)}</span><span className="data-row-meta">{item.visibility === "private" ? "Private" : "Shared"}</span><Link href={`/investigate?draft=${encodeURIComponent(item.id)}`}>Open</Link></div>) : <div className="empty-state"><div><span className="empty-state-icon"><FileSearch size={17} /></span><h3>{configured && user ? "Your cloud history is empty" : "No cloud history available"}</h3><p>Local-only drafts are shown separately on the overview page. Cloud records are not created automatically.</p><Link className="text-link" href="/investigate">Start an investigation <ArrowRight size={12} /></Link></div></div>}</div>
        <div className="data-panel"><div className="data-panel-head"><h2>Local browser drafts</h2><span className="form-hint">Not backed up</span></div>{localDrafts.length ? localDrafts.map((draft) => <div className="data-row" key={draft.id}><div className="data-row-main"><strong>{draft.title || "Untitled investigation"}</strong><small>{draft.submissionType} · {draft.claims.length} draft claim{draft.claims.length === 1 ? "" : "s"}</small></div><span className="data-row-meta">{formatted(draft.updatedAt)}</span><span className="data-row-meta">Not synced</span><Link href={`/investigate?draft=${encodeURIComponent(draft.id)}`}>Continue</Link></div>) : <div className="empty-state"><div><h3>No local drafts</h3><p>Drafts that have not been saved to a TRACE account may only be accessible from this browser.</p></div></div>}</div>
      </>}

      {view === "saved" && <div className="data-panel"><div className="data-panel-head"><h2>Saved report links</h2><span className="form-hint">Only report links you save</span></div>{configured && user && loaded && savedReports.length ? savedReports.map((item) => <div className="data-row" key={item.id}><div className="data-row-main"><strong>{item.title}</strong><small>Saved {formatted(item.created_at)} · link access can be revoked by the report owner</small></div><span className="data-row-meta">Saved to your account</span><span className="data-row-meta">—</span><Link href={`/r/${item.share_token}`}>Open</Link></div>) : <div className="empty-state"><div><span className="empty-state-icon"><LockKeyhole size={17} /></span><h3>{configured && user ? "No saved reports" : "Saved reports need a TRACE account"}</h3><p>Open a shareable report and choose “Save to workspace.” Unlisted links remain private to people who have the link.</p><Link className="text-link" href="/explore">Explore public reports <ArrowRight size={12} /></Link></div></div>}</div>}

      {view === "profile" && <div className="profile-form"><div className="workspace-panel-heading"><div><h2>Profile details</h2><p>Only you can read and update these profile fields.</p></div><span className="heading-mark"><UserRound size={17} /></span></div>{user ? <><p className="form-hint">Signed in as {user.email}</p>{profileReady && <form onSubmit={saveProfile}><div className="form-field"><label htmlFor="display-name">Display name</label><input id="display-name" maxLength={80} value={displayName} onChange={(event) => setDisplayName(event.target.value)} placeholder="Optional name" /></div><div className="form-field"><label htmlFor="locale">Preferred language tag</label><input id="locale" maxLength={20} value={locale} onChange={(event) => setLocale(event.target.value)} placeholder="en" /></div><button className="button button-dark" type="submit" disabled={busy}>{busy ? <LoaderCircle className="spin" size={14} /> : <Check size={14} />} Save profile</button></form>}</> : <div className="setup-notice"><strong>Account not signed in.</strong>Sign in to manage your profile. <Link href="/login">Sign in</Link></div>}</div>}

      {view === "settings" && <div className="profile-form"><div className="workspace-panel-heading"><div><h2>Account and privacy</h2><p>Manage local drafts and account access; review the deletion status below.</p></div><span className="heading-mark"><ShieldCheck size={17} /></span></div><div className="data-panel" style={{ marginTop: 0 }}><div className="data-panel-head"><h2>Local drafts</h2></div><div className="data-row"><div className="data-row-main"><strong>Clear this browser&apos;s TRACE drafts</strong><small>Removes {localDrafts.length} locally stored investigation{localDrafts.length === 1 ? "" : "s"}. Does not delete cloud data.</small></div><button className="icon-button" type="button" aria-label="Clear all local drafts" onClick={() => { if (window.confirm("Clear all TRACE local drafts from this browser?")) { window.localStorage.removeItem("trace.local-investigations.v1"); setLocalDrafts([]); setNotice("Local drafts cleared from this browser."); } }}><Trash2 size={14} /></button></div></div><div className="data-panel"><div className="data-panel-head"><h2>Account deletion</h2></div><div className="setup-notice"><strong>Self-service account deletion is paused.</strong> This deployment uses Supabase Auth shared with other products. TRACE will not delete the shared authentication account or risk cascading into another app. A TRACE-only deletion process has not been verified. Contact the TRACE operator through an approved support channel; no support contact is configured in this interface.</div></div>{user && <div className="setup-notice"><strong>Session controls</strong>Use the Workspace menu to sign out. Supabase's authentication provider manages the browser session and refresh token lifecycle.</div>}{!user && <div className="setup-notice"><strong>No account session.</strong>Sign in to access account controls. <Link href="/login">Sign in</Link></div>}</div>}

      <div className="workspace-below-note"><span><Cloud size={15} /> Data boundary</span><p>TRACE only reads cloud records through the signed-in user&apos;s public key and PostgreSQL Row Level Security. Administrative service-role credentials are never used in browser code.</p><Link href="/privacy">Privacy details <ArrowRight size={13} /></Link></div>
    </div>
  );
}
