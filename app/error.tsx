"use client";

import { useEffect } from "react";
import Link from "next/link";

export default function GlobalErrorBoundary({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  useEffect(() => { console.error("TRACE route error", error.digest ?? "unknown"); }, [error]);
  return <section className="page-hero"><div className="page-hero-inner"><p className="page-kicker">Something went wrong</p><h1>The investigation<br /><em>paused.</em></h1><p className="page-lede">This page could not be completed. No source has been marked verified as a result of this error.</p><div className="hero-actions"><button className="button button-dark" type="button" onClick={() => reset()}>Try again</button><Link className="button button-outline" href="/">Return to TRACE</Link></div></div></section>;
}
