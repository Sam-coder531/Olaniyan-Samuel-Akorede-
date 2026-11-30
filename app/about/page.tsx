import type { Metadata } from "next";
import { InfoPage } from "@/components/trace/InfoPage";

export const metadata: Metadata = { title: "About TRACE", description: "The TRACE product vision: evidence, context and honest uncertainty for digital information." };

export default function AboutPage() {
  return <InfoPage kicker="About TRACE" title={<>Understand the signal.<br /><em>Follow its context.</em></>} lede="TRACE is a digital evidence and context platform being built to help people investigate suspicious information without overstating what technology can know." sections={[
    { id: "purpose", title: "A platform for better questions", paragraphs: ["A screenshot, post or headline can travel far beyond the context that gave it meaning. People need a practical place to slow down, identify the claim, compare sources and see what remains uncertain." , "TRACE brings those steps into one considered workspace: claims, evidence relationships, provenance notes, timelines, limitations and readable reports. It is designed for individuals, researchers, journalists, educators and organisations." ] },
    { id: "principles", title: "What TRACE stands for", bullets: ["Evidence before confidence: no opaque score is a substitute for sources.", "Transparency over sensationalism: show what was and was not checked.", "Independent judgment: distinguish source reporting from TRACE's own review.", "Privacy by choice: a report is not public unless its owner intentionally shares it.", "International context: dates, languages, source identities and local context matter."] },
    { id: "limits", title: "What TRACE is not", paragraphs: ["TRACE is not a generic chatbot, a replacement for journalism, a court or a guarantee of truth. It should not be used to harass, dox, impersonate or target people. Automated tools can help organise evidence, but human review and due care remain essential."] },
    { id: "founder", title: "Founder and creator", paragraphs: ["TRACE was founded and created by Olaniyan Samuel Akorede, who owns the product vision and directs its development. The project may include AI-assisted code generation; it does not claim that generated code was personally written by the founder."], note: "The product name is provisional. Trademark and domain availability have not been checked." },
  ]} />;
}
