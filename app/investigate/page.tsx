import type { Metadata } from "next";
import { InvestigationWorkspace } from "@/components/trace/InvestigationWorkspace";

export const metadata: Metadata = {
  title: "Investigate",
  description: "Review claims, organise source references and create a transparent TRACE report.",
  robots: { index: false, follow: false },
};

export default function InvestigatePage() {
  return <InvestigationWorkspace />;
}
