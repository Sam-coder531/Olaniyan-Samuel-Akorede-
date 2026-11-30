import type { Metadata } from "next";
import { WorkspacePanel } from "@/components/trace/WorkspacePanel";
export const metadata: Metadata = { title: "Saved reports", robots: { index: false, follow: false } };
export default function SavedReportsPage() { return <WorkspacePanel view="saved" />; }
