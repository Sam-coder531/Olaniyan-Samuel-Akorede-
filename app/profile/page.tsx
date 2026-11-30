import type { Metadata } from "next";
import { WorkspacePanel } from "@/components/trace/WorkspacePanel";
export const metadata: Metadata = { title: "Profile", robots: { index: false, follow: false } };
export default function ProfilePage() { return <WorkspacePanel view="profile" />; }
