import type { Metadata } from "next";
import { WorkspacePanel } from "@/components/trace/WorkspacePanel";
export const metadata: Metadata = { title: "Workspace", robots: { index: false, follow: false } };
export default function DashboardPage() { return <WorkspacePanel view="dashboard" />; }
