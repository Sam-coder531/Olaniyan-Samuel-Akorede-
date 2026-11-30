"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { ArrowRight, CalendarDays, ExternalLink, Search } from "lucide-react";
import { useAuth } from "@/components/trace/AuthProvider";
import { StatusPill } from "@/components/trace/StatusPill";
import type { Assessment } from "@/lib/trace/types";

interface PublicReportItem {
  report_id: string;
  share_token: string;
  title: string;
  summary: string;
  overall_assessment: Assessment;
  created_at: string;
  claim_count: number;
}

function formatDate(value: string): string {
  try {
    return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeZone: Intl.DateTimeFormat().resolvedOptions().timeZone }).format(new Date(value));
  } catch {
    return "Date not available";
  }
}

export function ExploreReports() {
  const { supabase, configured } = useAuth();
  const [reports, setReports] = useState<PublicReportItem[]>([]);
  const [query, setQuery] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!configured || !supabase) {
      setLoading(false);
      return;
    }
    let alive = true;
    void (async () => {
      try {
        const { data, error: rpcError } = await supabase.rpc("list_public_reports", { p_limit: 40 });
        if (!alive) return;
        if (rpcError) setError("Public report listing is not available. The TRACE database migration may not be applied.");
        else setReports(Array.isArray(data) ? data as PublicReportItem[] : []);
      } catch {
        if (alive) setError("Public reports could not be loaded.");
      } finally {
        if (alive) setLoading(false);
      }
    })();
    return () => { alive = false; };
  }, [configured, supabase]);

  const filtered = useMemo(() => {
    const term = query.trim().toLowerCase();
    return term ? reports.filter((report) => `${report.title} ${report.summary}`.toLowerCase().includes(term)) : reports;
  }, [reports, query]);

  return (
    <div className="explore-page">
      <div className="explore-page-header"><div><p className="page-kicker">Explore · public reports</p><h1>Evidence, in context.</h1><p>Public reports published by their authors. Each source is presented as an unverified citation unless the report clearly states otherwise.</p></div><Link className="button button-dark" href="/investigate">Start an investigation <ArrowRight size={15} /></Link></div>
      <div className="search-controls"><label className="search-box"><Search size={14} /><input aria-label="Search public reports" placeholder="Search titles and summaries" value={query} onChange={(event) => setQuery(event.target.value)} /></label></div>
      {error && <div className="alert-box error" role="alert">{error}</div>}
      {loading ? <div className="empty-state"><div><h3>Loading public reports…</h3></div></div> : !configured ? <div className="empty-state"><div><h3>No public report service connected</h3><p>A dedicated TRACE database has not been configured. The fictional homepage demonstration is not included here as real evidence.</p><Link className="text-link" href="/methodology">Read the methodology <ArrowRight size={13} /></Link></div></div> : filtered.length === 0 ? <div className="empty-state"><div><span className="empty-state-icon"><Search size={17} /></span><h3>{query ? "No matching public reports" : "No public reports yet"}</h3><p>{query ? "Try another search term." : "TRACE does not seed public reports or invent investigations. Reports appear here only after an author publishes one."}</p></div></div> : <div className="report-card-grid">{filtered.map((report) => <Link href={`/r/${report.share_token}`} className="report-list-card" key={report.report_id}><div className="report-list-card-top"><span className="micro-label">PUBLIC INVESTIGATION · {report.claim_count} CLAIM{report.claim_count === 1 ? "" : "S"}</span><StatusPill assessment={report.overall_assessment} compact /></div><h2>{report.title}</h2><p>{report.summary}</p><div className="report-list-card-footer"><span><CalendarDays size={11} /> Updated {formatDate(report.created_at)}</span><span>Read report <ArrowRight size={13} /></span></div></Link>)}</div>}
      <p className="form-hint" style={{ marginTop: 22 }}><ExternalLink size={12} style={{ verticalAlign: "-2px" }} /> Public reports are authored contributions, not a popularity-ranked truth feed. Report concerns or suggest corrections from an individual report page.</p>
    </div>
  );
}
