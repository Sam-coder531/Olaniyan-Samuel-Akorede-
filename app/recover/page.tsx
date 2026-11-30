import type { Metadata } from "next";
import { AuthForm } from "@/components/trace/AuthForm";
export const metadata: Metadata = { title: "Password recovery", robots: { index: false, follow: false } };
export default function RecoverPage() { return <AuthForm mode="recover" />; }
