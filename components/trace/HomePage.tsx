import Link from "next/link";
import {
  ArrowDownRight,
  ArrowRight,
  ArrowUpRight,
  ArrowUpRightFromSquare,
  Check,
  CircleDot,
  FileSearch,
  Fingerprint,
  GitCompareArrows,
  Globe2,
  Layers3,
  ShieldCheck,
  Sparkles,
  Waypoints,
} from "lucide-react";

function BrandMark() {
  return (
    <span className="hero-mark" aria-hidden="true">
      <svg viewBox="0 0 44 44" fill="none">
        <circle cx="22" cy="22" r="17" />
        <circle cx="22" cy="22" r="7" />
        <path d="M22 1.5v13M22 29.5v13M1.5 22h13M29.5 22h13" />
        <path d="m26.5 17.5 8-8" />
      </svg>
    </span>
  );
}

const steps = [
  { number: "01", title: "Bring the claim", text: "Start with text, a public link, or a local image or PDF. TRACE tells you exactly what it can and cannot inspect." },
  { number: "02", title: "Shape the question", text: "Review and edit claim candidates before research begins. Nothing is treated as a verdict just because a model says so." },
  { number: "03", title: "Compare the evidence", text: "Collect sources, record what each one supports or contradicts, and keep source limitations visible." },
  { number: "04", title: "Share the record", text: "Create a readable report with citations, dates, open questions and privacy controls you choose." },
];

const capabilities = [
  { icon: FileSearch, title: "Claim-by-claim workspace", text: "Break a complicated submission into clear questions that can be reviewed independently." },
  { icon: GitCompareArrows, title: "Evidence in context", text: "Keep supporting, contradicting and contextual information distinct—not flattened into one score." },
  { icon: Fingerprint, title: "Provenance, carefully", text: "Show what credentials and metadata can establish, and never treat their absence as proof of fakery." },
  { icon: Waypoints, title: "Traceable timeline", text: "Follow publication and investigation dates while making clock and access limitations explicit." },
  { icon: Layers3, title: "Transparent reports", text: "Citations, corrections, limitations and unresolved questions travel with every shared report." },
  { icon: ShieldCheck, title: "Privacy by choice", text: "Reports begin private. Public and unlisted sharing are deliberate actions, never defaults." },
];

export function HomePage() {
  return (
    <>
      <section className="hero-section">
        <div className="hero-orbit hero-orbit-one" aria-hidden="true" />
        <div className="hero-orbit hero-orbit-two" aria-hidden="true" />
        <div className="hero-grid">
          <div className="hero-copy">
            <div className="eyebrow"><span className="eyebrow-dot" /> A digital evidence &amp; context platform</div>
            <h1>Clarity starts<br />when you <em>follow</em><br />the source.</h1>
            <p className="hero-tagline">Understand what you&apos;re seeing. Follow the evidence.</p>
            <p className="hero-description">Investigate suspicious information, explore its sources, understand the evidence and share transparent reports—without pretending uncertainty has disappeared.</p>
            <div className="hero-actions">
              <Link className="button button-dark" href="/investigate">Start an investigation <ArrowUpRight size={17} /></Link>
              <Link className="button button-quiet" href="/explore">Explore reports <ArrowRight size={17} /></Link>
            </div>
            <div className="hero-assurance"><ShieldCheck size={15} /><span>Evidence before certainty</span><span className="assurance-separator" /><span>Private by default</span></div>
          </div>

          <div className="hero-visual" aria-label="Illustrative investigation workspace">
            <div className="hero-visual-topline"><span><BrandMark /> TRACE / FIELDNOTE</span><span className="demo-chip"><span /> FICTIONAL DEMO</span></div>
            <div className="hero-card">
              <div className="hero-card-heading"><div><span className="micro-label">INVESTIGATION · DEMO 014</span><h2>What does the notice actually say?</h2></div><span className="round-icon"><ArrowUpRightFromSquare size={15} /></span></div>
              <div className="hero-claim-box"><span className="claim-index">CLAIM 01</span><p>“A screenshot says a new public service rule begins next Monday.”</p><span className="claim-note">Fictional example · no real-world finding</span></div>
              <div className="source-flow">
                <div className="flow-line" aria-hidden="true" />
                <div className="source-row"><span className="source-symbol source-symbol-primary"><Globe2 size={15} /></span><div><strong>Official notice</strong><small>Primary source · publication date recorded</small></div><span className="source-check"><Check size={13} /></span></div>
                <div className="source-row"><span className="source-symbol source-symbol-context"><CircleDot size={15} /></span><div><strong>Earlier policy page</strong><small>Context · date requires comparison</small></div><span className="source-dash">—</span></div>
                <div className="source-row"><span className="source-symbol source-symbol-open"><ArrowDownRight size={15} /></span><div><strong>Original screenshot</strong><small>Provenance not inspected</small></div><span className="source-open">?</span></div>
              </div>
              <div className="hero-card-footer"><span className="footer-assessment-dot" /> <span>Assessment pending</span><span className="footer-card-date">No verdict implied</span></div>
            </div>
            <div className="hero-visual-foot"><span><Sparkles size={13} /> A workspace for human review</span><span>01 / 04</span></div>
          </div>
        </div>
        <div className="hero-scroll"><span>Scroll to explore</span><span className="scroll-rule" /></div>
      </section>

      <section className="principle-strip" aria-label="TRACE principles">
        <div><span>01</span> Follow the source</div><div><span>02</span> Compare the evidence</div><div><span>03</span> Make uncertainty visible</div><div><span>04</span> Share with care</div>
      </section>

      <section className="section section-process" id="how-it-works">
        <div className="section-header two-column-heading">
          <div><p className="eyebrow eyebrow-dark">A calmer way to investigate</p><h2>From a question<br />to a <em>traceable record.</em></h2></div>
          <p className="section-intro">TRACE helps you make sense of what you see online by bringing claims, sources, context and uncertainty into one considered workflow.</p>
        </div>
        <div className="process-grid">
          {steps.map((step, index) => (
            <article className="process-step" key={step.number}>
              <div className="process-step-top"><span>{step.number}</span>{index < steps.length - 1 && <span className="process-connector" aria-hidden="true" />}</div>
              <h3>{step.title}</h3><p>{step.text}</p>
            </article>
          ))}
        </div>
      </section>

      <section className="capability-section">
        <div className="capability-layout">
          <div className="capability-intro"><p className="eyebrow">Built around evidence</p><h2>Not a verdict.<br /><em>A better view.</em></h2><p>TRACE is designed to help people ask more precise questions—not to replace reporting, expertise or independent judgment.</p><Link className="text-link text-link-light" href="/methodology">Read the methodology <ArrowUpRight size={15} /></Link></div>
          <div className="capability-grid">
            {capabilities.map(({ icon: Icon, title, text }, index) => <article className="capability-card" key={title}><div className="capability-card-head"><span className="capability-icon"><Icon size={17} strokeWidth={1.7} /></span><span className="capability-number">0{index + 1}</span></div><h3>{title}</h3><p>{text}</p></article>)}
          </div>
        </div>
      </section>

      <section className="section demo-section">
        <div className="demo-heading"><div><p className="eyebrow eyebrow-dark">A worked example</p><h2>See the process.<br /><em>Not a fake verdict.</em></h2></div><p>This fictional demonstration shows the shape of a TRACE report. It is not a real investigation and contains no real-world claim finding.</p></div>
        <div className="demo-report-card">
          <div className="demo-report-sidebar"><span className="micro-label">DEMONSTRATION REPORT</span><span className="demo-report-index">D / 01</span><div className="demo-report-mark"><FileSearch size={24} /></div><span className="demo-label">FICTIONAL · NOT A REAL FINDING</span></div>
          <div className="demo-report-body"><div className="demo-report-meta"><span>EXAMPLE INVESTIGATION</span><span>Assessment: Unverified</span></div><h3>“A screenshot announces a city-wide water interruption.”</h3><p className="demo-report-lead">A report is not a headline verdict. It is a record of what was submitted, what sources were reviewed and what remains unresolved.</p><div className="demo-report-evidence"><div><span className="mini-evidence-icon evidence-context"><Globe2 size={14} /></span><div><strong>Source identity</strong><small>Official notice not supplied in this fictional example</small></div><span className="evidence-status">Not assessed</span></div><div><span className="mini-evidence-icon evidence-open"><Fingerprint size={14} /></span><div><strong>Media provenance</strong><small>Credential data not available</small></div><span className="evidence-status">Not inspected</span></div></div><div className="demo-report-bottom"><span><span className="demo-dot" /> Demonstration data only</span><Link href="/methodology">How assessments work <ArrowUpRight size={14} /></Link></div></div>
        </div>
      </section>

      <section className="section transparency-section">
        <div className="transparency-intro"><p className="eyebrow eyebrow-dark">Trust is a practice</p><h2>What TRACE knows.<br /><em>What it doesn&apos;t.</em></h2><p>Tools can help gather and organise information. They cannot turn a source into truth by themselves.</p><Link className="text-link" href="/methodology">Explore our methodology <ArrowUpRight size={15} /></Link></div>
        <div className="transparency-list">
          <article><span>01</span><div><h3>Sources stay attached to claims</h3><p>Reports show where a statement came from and whether it is a user-submitted source or a retrieval result.</p></div><Check size={17} /></article>
          <article><span>02</span><div><h3>Absence is not a verdict</h3><p>Missing metadata, a low AI detector score or an inaccessible page does not prove a claim is false.</p></div><Check size={17} /></article>
          <article><span>03</span><div><h3>Inconclusive is a valid outcome</h3><p>When evidence is thin, conflicting or unavailable, TRACE keeps the question open.</p></div><Check size={17} /></article>
          <article><span>04</span><div><h3>Sharing is a choice</h3><p>Investigations begin private. Public and unlisted reports require an intentional change and review.</p></div><Check size={17} /></article>
        </div>
      </section>

      <section className="global-section">
        <div className="global-graphic" aria-hidden="true"><span className="global-ring ring-a" /><span className="global-ring ring-b" /><span className="global-ring ring-c" /><span className="global-center"><Globe2 size={25} /></span><span className="global-dot dot-a" /><span className="global-dot dot-b" /><span className="global-dot dot-c" /><span className="global-dot dot-d" /></div>
        <div className="global-copy"><p className="eyebrow">Designed for a connected world</p><h2>One information space.<br /><em>Many contexts.</em></h2><p>Claims cross borders, languages and communities. TRACE is being built with international formats, timezone-aware dates and a foundation ready for more languages—starting with English.</p><div className="global-facts"><span><Globe2 size={15} /> International by design</span><span><Layers3 size={15} /> Local context matters</span></div></div>
      </section>

      <section className="founder-section">
        <div className="founder-inner"><div className="founder-overline"><span className="founder-line" /> THE IDEA BEHIND TRACE</div><div className="founder-content"><BrandMark /><div><p className="eyebrow">Founder &amp; Creator</p><h2>Olaniyan Samuel<br /><em>Akorede</em></h2><p>TRACE is a product vision led by Olaniyan Samuel Akorede: a more transparent way to understand digital information through evidence, context and honest uncertainty.</p><p className="founder-credit-note">The founder directs TRACE&apos;s development. Code may be AI-assisted; no claim is made that all code was personally written by the founder.</p><Link className="text-link text-link-light" href="/founder">Meet the founder <ArrowUpRight size={15} /></Link></div></div></div>
      </section>

      <section className="closing-cta"><div><p className="eyebrow eyebrow-dark">Start with a question</p><h2>Follow the thread.<br /><em>Find the context.</em></h2></div><div className="closing-cta-right"><p>Bring a claim, a link or a piece of media. TRACE will help you organise the evidence—and be clear about what is still unknown.</p><Link className="button button-dark" href="/investigate">Open the investigation workspace <ArrowUpRight size={17} /></Link></div></section>
    </>
  );
}
