import type { Metadata } from "next";
import { AdminPanel } from "@/components/trace/AdminPanel";
export const metadata: Metadata = { title: "Moderation", robots: { index: false, follow: false } };
export default function ModerationPage() { return <AdminPanel mode="moderation" />; }
