import type { Metadata } from "next";
import { FaqPage } from "@/components/trace/FaqPage";

export const metadata: Metadata = { title: "Frequently asked questions", description: "Answers about TRACE's investigations, evidence, privacy and current limitations." };
export default function Page() { return <FaqPage />; }
