import Link from "next/link";
import { ArrowLeft, CalendarClock, ExternalLink, FileText, Info, ShieldCheck } from "lucide-react";
import { StatusPill } from "@/components/trace/StatusPill";
import { ReportActions } from "@/components/trace/ReportActions";
import type { SharedReportRecord } from "@/lib/trace/server";
import { ASSESSMENT_LABELS, EVIDENCE_RELATION_LABELS } from "@/lib/trace/types";

function formatDate(value: string | null | undefined): string {
  if (!value) return "Date not supplied";
  try { return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short", timeZone: Intl.DateTimeFormat().resolvedOptions().timeZone }).format(new Date(value)); }
  catch { return "Date not supplied"; }
}

export function PublicReport({ report }: { report: SharedReportRecord }) {
  const content = report.content;
  const sources = content.claims.flatMap((claim) => claim.citations);
  return (
    <div className="report-page">
      <p className="page-kicker"><Link href="/explore"><ArrowLeft size={12} /> Public reports</Link> / Investigation</p>
      <div className="report-page-layout">
        <article className="report-document">
          <div className="report-doc-meta"><span>TRACE INVESTIGATION · VERSION {report.version}</span><span>{report.visibility === "public" ? "Public report" : "Unlisted report"}</span></div>
          <h1>{content.title}</h1>
          <p className="report-lead">{content.summary}</p>
          <div className="report-report-assessment"><StatusPill assessment={content.overallAssessment} /><p>{content.overallExplanation || "No overall explanation supplied. Review the claim-level assessments and citations below."}</p></div>
          {report.version > 1 && report.correction_note.trim() && <div className="report-correction-note"><strong>Correction or update · version {report.version}</strong><p>{report.correction_note}</p></div>}
          <div className="report-document-section"><h2>Claims and assessments</h2>
            {content.claims.length ? content.claims.map((claim, index) => <section className="report-detail-card" key={`${index}-${claim.text.slice(0, 20)}`}><div className="report-claim-meta"><span className="claim-index">CLAIM {String(index + 1).padStart(2, "0")}</span><StatusPill assessment={claim.assessment} compact /></div><h3>{claim.text}</h3><p>{claim.explanation || "No explanation supplied."}</p><div className="report-citations-list"><strong>Evidence cited</strong>{claim.citations.length ? claim.citations.map((citation, citationIndex) => <div className="report-detail-source" key={`${citation.url}-${citationIndex}`}><span>{EVIDENCE_RELATION_LABELS[citation.relationship]} · Unverified citation</span><span>{citation.publisher}{citation.publishedAt ? ` · ${formatDate(citation.publishedAt)}` : ""}</span>{citation.excerpt && <p>{citation.excerpt}</p>}{citation.url.startsWith("https://") ? <a href={citation.url} target="_blank" rel="noopener noreferrer">{citation.title} <ExternalLink size={11} /></a> : <span>Source URL unavailable</span>}</div>) : <p>No citations attached. The claim remains unverified; no conclusion should be inferred from missing sources.</p>}</div></section>) : <p>No claims are included in this report snapshot.</p>}
          </div>
          {content.sourceUrl && <div className="report-document-section"><h2>Submitted source</h2><p className="report-lead">The report author chose to include a source link. TRACE has not fetched or checked this page.</p>{content.sourceUrl.startsWith("https://") && <a className="report-source-link" href={content.sourceUrl} target="_blank" rel="noopener noreferrer">Open submitted source <ExternalLink size={12} /></a>}</div>}
          <div className="report-document-section"><h2>Investigation timeline</h2><div className="report-timeline">{content.timeline.map((event, index) => <div className="report-timeline-item" key={`${event.label}-${index}`}><strong>{event.label}</strong><small>{formatDate(event.timestamp)} · {event.note}</small></div>)}</div></div>
          {report.history?.length > 0 && <div className="report-document-section"><h2>Correction &amp; update history</h2>{report.history.map((entry) => <div className="report-detail-card" key={`${entry.version}-${entry.published_at}`}><h3>Version {entry.version}</h3><p>{formatDate(entry.published_at)}{entry.change_note ? ` · ${entry.change_note}` : " · Earlier published version"}</p></div>)}</div>}
          <div className="report-document-section"><h2>Sources and limitations</h2>{sources.length > 0 && <ol className="report-source-list">{sources.map((source, index) => <li key={`${source.url}-${index}`}>{source.publisher}: {source.title}{source.url.startsWith("https://") && <> — <a href={source.url} target="_blank" rel="noopener noreferrer">source <ExternalLink size={10} /></a></>}</li>)}</ol>}<ul className="limitations-list">{content.limitations.map((item, index) => <li key={`${index}-${item.slice(0, 30)}`}>{item}</li>)}</ul><div className="provenance-note"><ShieldCheck size={15} /><div><strong>Provenance status: not inspected</strong><p>{content.provenance.explanation}</p></div></div></div>
          <div className="report-document-bottom"><span><CalendarClock size={13} /> Report updated {formatDate(report.published_at)}</span><span><FileText size={13} /> Author label: {content.authorLabel}</span></div>
        </article>
        <aside className="report-aside-stack"><ReportActions reportId={report.report_id} shareToken={report.share_token ?? ""} title={content.title} /><div className="report-aside-card"><h2>How to read this</h2><p><Info size={12} /> A label represents the report author&apos;s assessment, not an automated TRACE finding. Open the citations, compare the context and consider the limitations before sharing.</p><Link className="text-link" href="/methodology">Read methodology <span aria-hidden="true">↗</span></Link></div></aside>
      </div>
    </div>
  );
}
