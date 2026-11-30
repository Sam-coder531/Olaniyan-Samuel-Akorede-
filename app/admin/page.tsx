import type { Metadata } from "next";
import { AdminPanel } from "@/components/trace/AdminPanel";
export const metadata: Metadata = { title: "Administration", robots: { index: false, follow: false } };
export default function AdminPage() { return <AdminPanel mode="admin" />; }
