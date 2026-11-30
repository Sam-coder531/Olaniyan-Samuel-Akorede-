import type { Metadata } from "next";
import { AuthForm } from "@/components/trace/AuthForm";
export const metadata: Metadata = { title: "Reset password", robots: { index: false, follow: false } };
export default function ResetPasswordPage() { return <AuthForm mode="reset" />; }
