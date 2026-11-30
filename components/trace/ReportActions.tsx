"use client";

import Link from "next/link";
import { useState } from "react";
import { AlertTriangle, BookmarkPlus, Check, ClipboardCopy, LoaderCircle, MessageSquareText, Send } from "lucide-react";
import { useAuth } from "@/components/trace/AuthProvider";
import { validatePublicHttpsUrl } from "@/lib/trace/validation";

export function ReportActions({ reportId, shareToken, title }: { reportId: string; shareToken: string; title: string }) {
  const { supabase, configured, user } = useAuth();
  const [open, setOpen] = useState<"source" | "correction" | "report" | null>(null);
  const [source, setSource] = useState({ title: "", url: "", note: "" });
  const [correction, setCorrection] = useState({ title: "", content: "" });
  const [reason, setReason] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);

  async function saveReport() {
    setMessage(""); setError("");
    if (!user || !supabase) return;
    setBusy(true);
    const { error: insertError } = await supabase.from("saved_reports").upsert({
      user_id: user.id,
      share_token: shareToken,
      title: title.slice(0, 240),
    }, { onConflict: "user_id,share_token" });
    setBusy(false);
    if (insertError) setError("This report could not be saved. Confirm the TRACE database migration is installed.");
    else { setSaved(true); setMessage("Report saved to your workspace."); }
  }

  async function submitSource(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault(); setMessage(""); setError("");
    if (!user || !supabase) { setError("Sign in to submit a source suggestion."); return; }
    if (!source.title.trim()) { setError("Add a source title."); return; }
    const urlCheck = validatePublicHttpsUrl(source.url);
    if (!urlCheck.valid) { setError(urlCheck.reason ?? "Use a secure public HTTPS source URL."); return; }
    setBusy(true);
    const { error: insertError } = await supabase.from("community_submissions").insert({
      submitted_by: user.id,
      share_token: shareToken,
      kind: "source_suggestion",
      title: source.title.trim(),
      content: source.note.trim(),
      source_url: source.url.trim(),
      status: "pending",
    });
    setBusy(false);
    if (insertError) setError("The source suggestion could not be submitted. It is not visible to readers until the moderation system is configured and the item is reviewed.");
    else { setMessage("Suggestion submitted for review. Community submissions are unverified and are not added to the report automatically."); setSource({ title: "", url: "", note: "" }); setOpen(null); }
  }

  async function submitCorrection(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault(); setMessage(""); setError("");
    if (!user || !supabase) { setError("Sign in to submit a correction suggestion."); return; }
    if (!correction.title.trim() || correction.title.trim().length > 240) { setError("Add a short correction title."); return; }
    if (correction.content.trim().length < 12) { setError("Describe the suggested correction in at least 12 characters."); return; }
    setBusy(true);
    const { error: insertError } = await supabase.from("community_submissions").insert({
      submitted_by: user.id,
      share_token: shareToken,
      kind: "correction",
      title: correction.title.trim(),
      content: correction.content.trim(),
      status: "pending",
    });
    setBusy(false);
    if (insertError) setError("The correction suggestion could not be submitted. It is not visible to readers until the moderation system is configured and the item is reviewed.");
    else { setMessage("Correction suggestion submitted for review. It does not change the report automatically."); setCorrection({ title: "", content: "" }); setOpen(null); }
  }

  async function submitReport(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault(); setMessage(""); setError("");
    if (!user || !supabase) { setError("Sign in to report a concern."); return; }
    if (reason.trim().length < 12) { setError("Add at least 12 characters describing the concern."); return; }
    setBusy(true);
    const { error: insertError } = await supabase.from("moderation_reports").insert({
      reported_by: user.id,
      report_id: reportId,
      share_token: shareToken,
      reason: reason.trim(),
      status: "pending",
    });
    setBusy(false);
    if (insertError) setError("Your report could not be submitted. Moderation storage may not be configured.");
    else { setMessage("Concern submitted for moderator review."); setReason(""); setOpen(null); }
  }

  async function copyLink() {
    try { await navigator.clipboard.writeText(window.location.href); setMessage("Report link copied."); }
    catch { setError("Clipboard access was unavailable. Copy the URL from your address bar."); }
  }

  return (
    <div className="report-aside-stack">
      <section className="report-aside-card"><h2>Share this report</h2><p>Only share if you have reviewed the cited sources and the report does not expose personal or sensitive information.</p><button className="button button-dark" type="button" onClick={() => void copyLink()}><ClipboardCopy size={13} /> Copy report link</button>
        {configured && user ? <button className="button button-light" type="button" onClick={() => void saveReport()} disabled={busy || saved}>{busy ? <LoaderCircle className="spin" size={13} /> : saved ? <Check size={13} /> : <BookmarkPlus size={13} />}{saved ? "Saved" : "Save to workspace"}</button> : <p>{configured ? <Link href="/login">Sign in</Link> : "Saved-report storage is not configured."}</p>}
      </section>
      <section className="report-aside-card"><h2>Improve the record</h2><p>Suggestions stay unverified until a moderator reviews them. They do not change this report automatically.</p>
        {configured && user ? <><button className="button button-light" type="button" onClick={() => { setOpen(open === "source" ? null : "source"); setError(""); setMessage(""); }}><MessageSquareText size={13} /> Suggest a source</button><button className="button button-light" type="button" onClick={() => { setOpen(open === "correction" ? null : "correction"); setError(""); setMessage(""); }}><MessageSquareText size={13} /> Suggest a correction</button><button className="button button-light" type="button" onClick={() => { setOpen(open === "report" ? null : "report"); setError(""); setMessage(""); }}><AlertTriangle size={13} /> Report a concern</button></> : <p>{configured ? <Link href="/login">Sign in</Link> : "Community review is not configured."}</p>}
        {open === "source" && <form className="feedback-form" onSubmit={submitSource}><div className="form-field"><label htmlFor="suggestion-title">Source title</label><input id="suggestion-title" required maxLength={240} value={source.title} onChange={(event) => setSource((current) => ({ ...current, title: event.target.value }))} /></div><div className="form-field"><label htmlFor="suggestion-url">Secure URL</label><input id="suggestion-url" type="url" required maxLength={2_048} value={source.url} onChange={(event) => setSource((current) => ({ ...current, url: event.target.value }))} placeholder="https://…" /></div><div className="form-field"><label htmlFor="suggestion-note">Why is this relevant?</label><textarea id="suggestion-note" maxLength={1_000} value={source.note} onChange={(event) => setSource((current) => ({ ...current, note: event.target.value }))} /></div><button className="button button-outline" type="submit" disabled={busy}>{busy ? <LoaderCircle className="spin" size={13} /> : <Send size={13} />} Submit for review</button></form>}
        {open === "correction" && <form className="feedback-form" onSubmit={submitCorrection}><div className="form-field"><label htmlFor="correction-title">Correction title</label><input id="correction-title" required maxLength={240} value={correction.title} onChange={(event) => setCorrection((current) => ({ ...current, title: event.target.value }))} /></div><div className="form-field"><label htmlFor="correction-content">What should be corrected?</label><textarea id="correction-content" required minLength={12} maxLength={2_000} value={correction.content} onChange={(event) => setCorrection((current) => ({ ...current, content: event.target.value }))} /></div><button className="button button-outline" type="submit" disabled={busy}>{busy ? <LoaderCircle className="spin" size={13} /> : <Send size={13} />} Submit for review</button></form>}
        {open === "report" && <form className="feedback-form" onSubmit={submitReport}><div className="form-field"><label htmlFor="report-reason">Describe the issue</label><textarea id="report-reason" required minLength={12} maxLength={1_000} value={reason} onChange={(event) => setReason(event.target.value)} placeholder="Correction, privacy concern, abuse or citation problem" /></div><button className="button button-outline" type="submit" disabled={busy}>{busy ? <LoaderCircle className="spin" size={13} /> : <Send size={13} />} Send to moderation</button></form>}
        {error && <div className="alert-box error" role="alert">{error}</div>}{message && <div className="alert-box success" role="status">{message}</div>}
      </section>
    </div>
  );
}
