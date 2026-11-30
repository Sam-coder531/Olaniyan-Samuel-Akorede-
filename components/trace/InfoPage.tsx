import type { ReactNode } from "react";
import { PageHero } from "@/components/trace/PageHero";

export interface InfoSection {
  id: string;
  title: string;
  paragraphs?: string[];
  bullets?: string[];
  note?: string;
}

export function InfoPage({
  kicker,
  title,
  lede,
  sections,
  closing,
}: {
  kicker: string;
  title: ReactNode;
  lede: string;
  sections: InfoSection[];
  closing?: ReactNode;
}) {
  return (
    <>
      <PageHero kicker={kicker} title={title} lede={lede} />
      <div className="content-page">
        <div className="content-grid">
          <aside className="content-sidebar" aria-label="On this page">
            <p className="content-sidebar-label">On this page</p>
            {sections.map((section) => <a key={section.id} href={`#${section.id}`}>{section.title}</a>)}
          </aside>
          <article className="content-article">
            {sections.map((section, index) => (
              <section id={section.id} key={section.id}>
                <h2>{section.title}</h2>
                {section.paragraphs?.map((paragraph, paragraphIndex) => <p key={`${section.id}-p-${paragraphIndex}`}>{paragraph}</p>)}
                {section.bullets && <ul>{section.bullets.map((bullet) => <li key={bullet}>{bullet}</li>)}</ul>}
                {section.note && <div className="content-callout"><strong>{index === 0 ? "Current status. " : "Important. "}</strong>{section.note}</div>}
              </section>
            ))}
            {closing && <div className="content-callout">{closing}</div>}
          </article>
        </div>
      </div>
    </>
  );
}
