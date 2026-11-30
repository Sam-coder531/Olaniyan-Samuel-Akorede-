import Link from "next/link";
import { ArrowLeft, Compass } from "lucide-react";

export default function NotFound() {
  return <section className="page-hero"><div className="page-hero-inner"><p className="page-kicker">404 · Not found</p><h1>This trail doesn&apos;t<br /><em>lead anywhere.</em></h1><p className="page-lede">The page may have moved, the report link may have been revoked, or the address may be incomplete.</p><Link className="button button-dark" href="/"><ArrowLeft size={15} /> Return to TRACE</Link><span aria-hidden="true" style={{ marginLeft: 15, color: "#99713d" }}><Compass size={19} /></span></div></section>;
}
