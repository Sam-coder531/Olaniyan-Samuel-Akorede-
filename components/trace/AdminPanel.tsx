"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Activity, Check, CircleAlert, LoaderCircle, ShieldCheck } from "lucide-react";
import { useAuth } from "@/components/trace/AuthProvider";

interface Health { integrations?: Record<string, string>; status?: string }
interface QueueItem {
  moderation_report_id: string;
  share_token: string;
  reason: string;
  status: string;
  created_at: string;
  report_title: string;
}
interface CommunityQueueItem {
  community_submission_id: string;
  share_token: string;
  kind: string;
  title: string;
  content: string;
  source_url: string | null;
  status: string;
  created_at: string;
  report_title: string;
}

const metricsKeys: Array<[string, string]> = [
  ["registered_users", "Registered accounts"],
  ["investigations", "Investigations"],
  ["completed_investigations", "Reports saved"],
  ["public_reports", "Public reports"],
  ["pending_community_submissions", "Community queue"],
  ["pending_moderation_reports", "Moderation queue"],
];

function formatted(value: string) {
  try { return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short", timeZone: Intl.DateTimeFormat().resolvedOptions().timeZone }).format(new Date(value)); }
  catch { return "Date unavailable"; }
}

export function AdminPanel({ mode }: { mode: "admin" | "moderation" }) {
  const { supabase, configured, user, loading: authLoading } = useAuth();
  const [authorized, setAuthorized] = useState<boolean | null>(null);
  const [metrics, setMetrics] = useState<Record<string, number | string> | null>(null);
  const [queue, setQueue] = useState<QueueItem[]>([]);
  const [communityQueue, setCommunityQueue] = useState<CommunityQueueItem[]>([]);
  const [health, setHealth] = useState<Health | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busyId, setBusyId] = useState("");

  useEffect(() => {
    if (process.env.NEXT_PUBLIC_TRACE_STATIC_PAGES === "true") return;
    fetch("/api/health", { cache: "no-store" }).then((response) => response.json()).then(setHealth).catch(() => setHealth(null));
  }, []);

  useEffect(() => {
    if (!configured || !supabase || !user) { setAuthorized(false); return; }
    let alive = true;
    const load = async () => {
      setError("");
      const staff = mode === "admin" ? "current_user_is_admin" : "current_user_is_staff";
      const { data: roleData, error: roleError } = await supabase.rpc(staff);
      if (!alive) return;
      if (roleError || roleData !== true) { setAuthorized(false); return; }
      setAuthorized(true);
      if (mode === "admin") {
        const { data, error: metricsError } = await supabase.rpc("get_admin_dashboard_metrics");
        if (!alive) return;
        if (metricsError) setError("Administrative metrics are not available. Confirm the TRACE migration and server-side role assignment.");
        else setMetrics((data ?? null) as Record<string, number | string> | null);
      } else {
        const [moderationResult, communityResult] = await Promise.all([
          supabase.rpc("get_moderation_queue", { p_limit: 50 }),
          supabase.rpc("get_community_submission_queue", { p_limit: 50 }),
        ]);
        if (!alive) return;
        if (moderationResult.error) setError("The moderation concern queue could not be loaded.");
        else setQueue(Array.isArray(moderationResult.data) ? moderationResult.data as QueueItem[] : []);
        if (communityResult.error) setError((current) => current || "The community correction and source-suggestion queue could not be loaded.");
        else setCommunityQueue(Array.isArray(communityResult.data) ? communityResult.data as CommunityQueueItem[] : []);
      }
    };
    void load().catch(() => { if (alive) { setAuthorized(false); setError("Administrative access could not be confirmed."); } });
    return () => { alive = false; };
  }, [configured, supabase, user, mode]);

  async function resolveItem(id: string, status: "under_review" | "resolved" | "dismissed") {
    if (!supabase) return;
    setError(""); setNotice(""); setBusyId(id);
    const { data, error: rpcError } = await supabase.rpc("resolve_moderation_report", {
      p_moderation_report_id: id,
      p_status: status,
      p_resolution_note: "Reviewed in TRACE moderation workspace.",
    });
    setBusyId("");
    if (rpcError || data !== true) { setError("The moderation action was not completed."); return; }
    setNotice(`Moderation report marked ${status.replace("_", " ")}. An audit event was written.`);
    setQueue((items) => status === "under_review" ? items.map((item) => item.moderation_report_id === id ? { ...item, status } : item) : items.filter((item) => item.moderation_report_id !== id));
  }

  async function resolveCommunityItem(id: string, status: "under_review" | "accepted" | "rejected") {
    if (!supabase) return;
    setError(""); setNotice(""); setBusyId(id);
    const { data, error: rpcError } = await supabase.rpc("resolve_community_submission", {
      p_community_submission_id: id,
      p_status: status,
      p_resolution_note: "Reviewed in TRACE moderation workspace.",
    });
    setBusyId("");
    if (rpcError || data !== true) { setError("The community review action was not completed."); return; }
    setNotice(`Community submission marked ${status}. Accepted suggestions are still not published automatically.`);
    setCommunityQueue((items) => status === "under_review" ? items.map((item) => item.community_submission_id === id ? { ...item, status } : item) : items.filter((item) => item.community_submission_id !== id));
  }

  const title = mode === "admin" ? "Platform administration" : "Moderation queue";
  return (
    <div className="workspace-page">
      <p className="page-kicker">Restricted workspace</p><h1>{title}</h1><p className="workspace-page-lede">Access is checked by a server-side Supabase role function. Browser-supplied role values are not accepted.</p>
      {error && <div className="alert-box error" role="alert"><CircleAlert size={15} />{error}</div>}{notice && <div className="alert-box success" role="status"><Check size={15} />{notice}</div>}
      {!configured && <div className="setup-notice"><strong>Admin services are not connected.</strong>TRACE Supabase is not configured. No connected shared database has been modified or reused.</div>}
      {configured && !user && <div className="setup-notice"><strong>Sign in required.</strong><Link href="/login">Sign in</Link> with an administrator or moderator account.</div>}
      {(authLoading || (configured && user && authorized === null)) && <div className="empty-state"><div><LoaderCircle className="spin" size={20} /><p>Verifying access…</p></div></div>}
      {configured && user && authorized === false && !authLoading && <div className="empty-state"><div><span className="empty-state-icon"><ShieldCheck size={17} /></span><h3>Access not granted</h3><p>This account does not have the required server-assigned role. Role assignment is manual and not available from the browser.</p></div></div>}
      {authorized && mode === "admin" && <>
        <div className="admin-badge"><ShieldCheck size={12} /> Verified administrator session</div>
        <div className="stat-grid" style={{ marginTop: 17 }}>{metricsKeys.map(([key, label]) => <div className="stat-card" key={key}><span>{label}</span><strong>{metrics ? String(metrics[key] ?? 0) : "—"}</strong></div>)}</div>
        <div className="data-panel"><div className="data-panel-head"><h2>Integration availability</h2><span className="form-hint">Presence only · not a full service test</span></div><table className="admin-table"><thead><tr><th>Integration</th><th>Status</th></tr></thead><tbody>{Object.entries(health?.integrations ?? {}).map(([name, status]) => <tr key={name}><td>{name.replaceAll(/([A-Z])/g, " $1").replaceAll("_", " ")}</td><td>{status.replaceAll("_", " ")}</td></tr>)}</tbody></table></div>
        <div className="setup-notice"><strong>Operational controls not connected.</strong>Automated suspension, distributed rate limiting, source-retrieval monitoring and durable analytics are not enabled. Do not treat this page as a full production operations console.</div>
        <p><Link className="text-link" href="/moderation">Open moderation queue <Activity size={13} /></Link></p>
      </>}
      {authorized && mode === "moderation" && <>
        <div className="admin-badge"><ShieldCheck size={12} /> Verified moderator session</div>
        <div className="data-panel" style={{ marginTop: 17 }}><div className="data-panel-head"><h2>Reports awaiting review</h2><span className="form-hint">{queue.length} current items</span></div>{queue.length ? <table className="admin-table"><thead><tr><th>Report</th><th>Concern</th><th>Received</th><th>Actions</th></tr></thead><tbody>{queue.map((item) => <tr key={item.moderation_report_id}><td>{item.report_title || "Shared report"}<br /><small>{item.moderation_report_id.slice(0, 8)}</small></td><td>{item.reason}</td><td>{formatted(item.created_at)}</td><td><div className="moderation-actions"><button className="button button-outline button-small" type="button" disabled={busyId === item.moderation_report_id} onClick={() => void resolveItem(item.moderation_report_id, "under_review")}>Review</button><button className="button button-dark button-small" type="button" disabled={busyId === item.moderation_report_id} onClick={() => void resolveItem(item.moderation_report_id, "resolved")}>Resolve</button><button className="button button-outline button-small" type="button" disabled={busyId === item.moderation_report_id} onClick={() => void resolveItem(item.moderation_report_id, "dismissed")}>Dismiss</button></div></td></tr>)}</tbody></table> : <div className="empty-state"><div><span className="empty-state-icon"><Check size={17} /></span><h3>No pending reports</h3><p>Moderation reports and community suggestions are held for review and are not published automatically.</p></div></div>}</div>
        <div className="data-panel" style={{ marginTop: 17 }}><div className="data-panel-head"><h2>Corrections and source suggestions</h2><span className="form-hint">{communityQueue.length} current items</span></div>{communityQueue.length ? <table className="admin-table"><thead><tr><th>Contribution</th><th>Related report</th><th>Received</th><th>Actions</th></tr></thead><tbody>{communityQueue.map((item) => <tr key={item.community_submission_id}><td><strong>{item.kind.replaceAll("_", " ")}: {item.title}</strong><p>{item.content || "No additional note supplied."}</p>{item.source_url?.startsWith("https://") && <a href={item.source_url} target="_blank" rel="noopener noreferrer">Open suggested source ↗</a>}</td><td>{item.report_title || "Shared report"}<br /><small>{item.status.replaceAll("_", " ")}</small></td><td>{formatted(item.created_at)}</td><td><div className="moderation-actions"><button className="button button-outline button-small" type="button" disabled={busyId === item.community_submission_id} onClick={() => void resolveCommunityItem(item.community_submission_id, "under_review")}>Review</button><button className="button button-dark button-small" type="button" disabled={busyId === item.community_submission_id} onClick={() => void resolveCommunityItem(item.community_submission_id, "accepted")}>Accept</button><button className="button button-outline button-small" type="button" disabled={busyId === item.community_submission_id} onClick={() => void resolveCommunityItem(item.community_submission_id, "rejected")}>Reject</button></div></td></tr>)}</tbody></table> : <div className="empty-state"><div><span className="empty-state-icon"><Check size={17} /></span><h3>No pending community submissions</h3><p>Correction requests and source suggestions wait here for staff review. Acceptance does not publish changes automatically.</p></div></div>}</div>
        <div className="setup-notice"><strong>Operational limits</strong>Account suspensions, automated content removal and independent content verification are not available in this build.</div>
      </>}
    </div>
  );
}
