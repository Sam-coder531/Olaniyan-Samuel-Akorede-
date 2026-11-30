import type { Metadata } from "next";
import { WorkspacePanel } from "@/components/trace/WorkspacePanel";
export const metadata: Metadata = { title: "Investigation history", robots: { index: false, follow: false } };
export default function HistoryPage() { return <WorkspacePanel view="history" />; }
