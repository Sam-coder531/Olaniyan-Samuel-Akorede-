import { PageHero } from "@/components/trace/PageHero";

const faqs = [
  { q: "Does TRACE automatically decide whether something is true?", a: "No. The current investigation workspace does not produce an automatic truth verdict. Claim splitting is a draft aid, and any assessment is selected by the investigator with an explanation. AI suggestions, when configured, are optional and do not determine truth." },
  { q: "Does TRACE open a link or download a submitted file?", a: "No, not in this build. Public HTTPS links are stored as references and are not fetched by TRACE. Supported local files are checked for a matching signature and hashed in your browser only. They are not uploaded; OCR, C2PA validation, malware scanning and content analysis are not configured." },
  { q: "What does an absent C2PA credential mean?", a: "Nothing conclusive about authenticity. Credentials may not exist, may be stripped or unsupported, and their presence alone does not prove that content is true. TRACE currently does not inspect or validate C2PA credentials." },
  { q: "Can I investigate without creating an account?", a: "Yes. The investigation flow can keep a draft in your browser's local storage and export a JSON report. Local drafts do not sync across devices, and clearing browser data may remove them. Cloud accounts require a dedicated TRACE Supabase project." },
  { q: "When is my information sent to an external service?", a: "Only if you choose an available integration. Before optional AI claim suggestions or published fact-check search, TRACE asks for consent and identifies what text will be sent. No such provider is configured by default. Account or report data is sent to Supabase only after an operator configures a dedicated project and you choose to sign in or save." },
  { q: "Can I make a report public?", a: "When cloud storage is configured, an owner may deliberately choose private, unlisted or public sharing. Private is the default. Review the content for personal information first. Local-only reports have no shareable web URL." },
  { q: "Are sources independently verified?", a: "No. A source listed in a report may be user-submitted or returned by a retrieval service. TRACE preserves its origin and labels it unverified unless a real verification process has been implemented. A source's reputation is not proof that an individual statement is correct." },
  { q: "How do corrections work?", a: "Cloud report versions are designed to be appended as corrections or updates. The database migration includes versioned report snapshots. A public release should also publish a correction policy and make change history visible. Local-only changes replace the saved browser draft." },
  { q: "Who created TRACE?", a: "TRACE was founded and created by Olaniyan Samuel Akorede, who owns the product vision and directs its development. The project may use AI-assisted coding; it does not claim that generated code was personally written by the founder." },
];

export function FaqPage() {
  return (
    <>
      <PageHero kicker="Questions & answers" title={<>Clear answers.<br /><em>Visible limits.</em></>} lede="What TRACE can do, what it cannot do yet, and how information is handled." />
      <div className="content-page"><article className="content-article"><div className="faq-list">{faqs.map((item) => <details key={item.q}><summary>{item.q}</summary><p>{item.a}</p></details>)}</div></article></div>
    </>
  );
}
