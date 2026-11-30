import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { PublicReport } from "@/components/trace/PublicReport";
import { getSharedReport } from "@/lib/trace/server";

export const dynamic = "force-dynamic";

export async function generateMetadata({ params }: { params: Promise<{ token: string }> }): Promise<Metadata> {
  const { token } = await params;
  const result = await getSharedReport(token);
  if (result.status !== "found") return { title: "Report unavailable", robots: { index: false, follow: false } };
  return {
    title: result.report.content.title,
    description: result.report.content.summary.slice(0, 155),
    robots: result.report.visibility === "public" ? { index: true, follow: true } : { index: false, follow: false },
    openGraph: { title: result.report.content.title, description: result.report.content.summary.slice(0, 155), type: "article" },
  };
}

export default async function SharedReportPage({ params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  const result = await getSharedReport(token);
  switch (result.status) {
    case "found":
      return <PublicReport report={result.report} />;
    case "not_found":
      notFound();
    case "unconfigured":
      return <section className="page-hero"><div className="page-hero-inner"><p className="page-kicker">Report unavailable</p><h1>Cloud reports are<br /><em>not connected.</em></h1><p className="page-lede">This TRACE deployment has no dedicated report database configured. Local drafts do not create public report URLs.</p></div></section>;
    case "error":
      return <section className="page-hero"><div className="page-hero-inner"><p className="page-kicker">Report could not be loaded</p><h1>This trail is<br /><em>temporarily unclear.</em></h1><p className="page-lede">The report service did not complete this request. Try again later or return to public reports.</p></div></section>;
  }
}
