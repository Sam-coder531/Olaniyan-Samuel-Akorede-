import Link from "next/link";
import { ArrowLeft, Compass } from "lucide-react";

export default function NotFound() {
  const staticPagesBuild = process.env.NEXT_PUBLIC_TRACE_STATIC_PAGES === "true";
  const message = staticPagesBuild
    ? "This GitHub Pages edition is static. Dynamic shared reports and server APIs cannot load here, and account/cloud features are not configured for this build. Local investigation drafts remain in this browser."
    : "The page may have moved, the report link may have been revoked, or the address may be incomplete.";
  return <section className="page-hero"><div className="page-hero-inner"><p className="page-kicker">404 · Not found</p><h1>This trail doesn&apos;t<br /><em>lead anywhere.</em></h1><p className="page-lede">{message}</p><Link className="button button-dark" href="/"><ArrowLeft size={15} /> Return to TRACE</Link><span aria-hidden="true" style={{ marginLeft: 15, color: "#99713d" }}><Compass size={19} /></span></div></section>;
}
