import Link from "next/link";
import { PageHero } from "@/components/trace/PageHero";

export function ContactNotice() {
  return (
    <>
      <PageHero kicker="Contact" title={<>Start a conversation.<br /><em>Share with care.</em></>} lede="A public support inbox has not been configured for TRACE yet. We will not pretend a message form is connected when it is not." />
      <div className="content-page">
        <div className="content-grid">
          <aside className="content-sidebar"><p className="content-sidebar-label">Before you write</p><a href="#status">Contact status</a><a href="#safety">Safety &amp; privacy</a><a href="#updates">Project updates</a></aside>
          <article className="content-article">
            <section id="status"><h2>Contact status</h2><p>The TRACE email and support-ticket integration are not configured. A dedicated contact channel should be established before a public launch.</p><div className="content-callout"><strong>Technical project channel. </strong>For code or documentation issues, use the repository on GitHub. Please do not include personal data, private evidence or sensitive allegations in a public issue.</div><p><Link className="text-link" href="https://github.com/Sam-coder531/Olaniyan-Samuel-Akorede-" target="_blank" rel="noopener noreferrer">Open the TRACE source repository <span aria-hidden="true">↗</span></Link></p></section>
            <section id="safety"><h2>Safety &amp; privacy</h2><p>Do not send credentials, private documents, personal information or evidence you do not have permission to share. The current build has no secure human-support or incident-response channel.</p></section>
            <section id="updates"><h2>Project updates</h2><p>TRACE is an evolving product vision. The name is provisional and trademark and domain availability have not been checked. Integration status is displayed honestly in the application and setup notes.</p></section>
          </article>
        </div>
      </div>
    </>
  );
}
