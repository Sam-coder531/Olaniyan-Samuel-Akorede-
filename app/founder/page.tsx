import type { Metadata } from "next";
import { InfoPage } from "@/components/trace/InfoPage";

export const metadata: Metadata = { title: "Founder", description: "Meet Olaniyan Samuel Akorede, founder and creator of TRACE." };

export default function FounderPage() {
  return <InfoPage kicker="Founder & creator" title={<>Olaniyan Samuel<br /><em>Akorede</em></>} lede="Founder and creator of TRACE, a product vision for making digital evidence easier to examine, explain and share responsibly." sections={[
    { id: "vision", title: "The vision", paragraphs: ["TRACE is built around a simple belief: people deserve a way to understand what they are seeing online without being asked to trust an opaque verdict. The product aims to connect claims with their sources, context and limits in a format that ordinary people can use." ] },
    { id: "leadership", title: "Product leadership", paragraphs: ["Olaniyan Samuel Akorede owns the TRACE product vision and directs its development. The founder's role is to define the problem, set the product's evidence-first principles and guide its growth toward a useful international platform." ] },
    { id: "commitment", title: "A commitment to responsible evidence", bullets: ["Make uncertainty visible instead of hiding it behind confidence scores.", "Do not fabricate sources, statistics, user stories or verification results.", "Protect private submissions and make report sharing an explicit choice.", "Correct material errors and preserve a readable report history.", "Treat TRACE's own limitations as part of the product, not fine print."] },
  ]} closing={<>TRACE is a product in development. Read its published status notes for the current availability and limitations of each feature.</>} />;
}
