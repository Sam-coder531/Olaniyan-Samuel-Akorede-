import type { Metadata } from "next";
import { HomePage } from "@/components/trace/HomePage";

export const metadata: Metadata = {
  title: "TRACE — Understand what you're seeing. Follow the evidence.",
  description:
    "Investigate suspicious information, explore its sources, understand the evidence and share transparent reports.",
};

export default function Page() {
  return <HomePage />;
}
