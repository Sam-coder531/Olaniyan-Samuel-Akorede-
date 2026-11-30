import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = {
  title: "Shared report links",
  robots: { index: false, follow: false },
};

export default function SharedReportNotice() {
  return (
    <section className="page-hero">
      <div className="page-hero-inner">
        <p className="page-kicker">Static GitHub Pages edition</p>
        <h1>Shared reports need<br /><em>a server runtime.</em></h1>
        <p className="page-lede">This GitHub Pages copy is a static edition. Dynamic report links, server APIs, AI suggestions and published fact-check search require the full TRACE deployment on a server-capable host.</p>
        <Link className="button button-dark" href="/reports">Browse report information</Link>
      </div>
    </section>
  );
}
